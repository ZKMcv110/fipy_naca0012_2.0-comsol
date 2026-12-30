"""七参数 MLP-CNN 及 Conditional U-Net 网络结构和标量预测入口。

兼容现有 state_dict，不修改模型参数或场分支。
"""
from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F


class ParamToFieldNet(nn.Module):
    def __init__(self, output_hw: tuple[int, int], latent_dim: int = 256):
        super().__init__()
        self.output_hw = output_hw
        self.encoder = nn.Sequential(
            nn.Linear(7, 128),
            nn.ReLU(),
            nn.Linear(128, latent_dim),
            nn.ReLU(),
        )
        self.seed_h, self.seed_w = 5, 8
        self.to_seed = nn.Linear(latent_dim, 128 * self.seed_h * self.seed_w)
        self.decoder = nn.Sequential(
            nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False),
            nn.Conv2d(128, 96, 3, padding=1),
            nn.ReLU(),
            nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False),
            nn.Conv2d(96, 64, 3, padding=1),
            nn.ReLU(),
            nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False),
            nn.Conv2d(64, 32, 3, padding=1),
            nn.ReLU(),
            nn.Conv2d(32, 4, 3, padding=1),
        )
        self.head = nn.Sequential(
            nn.Linear(latent_dim, 128),
            nn.ReLU(),
            nn.Linear(128, 2),
        )

    def predict_scalars(self, params: torch.Tensor) -> torch.Tensor:
        """只计算归一化标量；不构造场张量，保留参数梯度。"""
        return self.head(self.encoder(params))

    def forward(self, params: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        latent = self.encoder(params)
        seed = self.to_seed(latent).view(-1, 128, self.seed_h, self.seed_w)
        field = self.decoder(seed)
        field = F.interpolate(field, size=self.output_hw, mode="bilinear", align_corners=False)
        return field, self.head(latent)


class ConvBlock(nn.Module):
    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(in_channels, out_channels, 3, padding=1),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_channels, out_channels, 3, padding=1),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


class ConditionalUNet(nn.Module):
    def __init__(
        self,
        output_hw: tuple[int, int],
        output_channels: int = 4,
        spatial_channels: int = 4,
        latent_dim: int = 128,
        latent_channels: int = 16,
        base_channels: int = 32,
    ):
        super().__init__()
        self.output_hw = output_hw
        self.param_encoder = nn.Sequential(
            nn.Linear(7, 128),
            nn.ReLU(inplace=True),
            nn.Linear(128, latent_dim),
            nn.ReLU(inplace=True),
        )
        self.latent_to_map = nn.Linear(latent_dim, latent_channels)
        in_channels = spatial_channels + latent_channels
        self.enc1 = ConvBlock(in_channels, base_channels)
        self.enc2 = ConvBlock(base_channels, base_channels * 2)
        self.enc3 = ConvBlock(base_channels * 2, base_channels * 4)
        self.bridge = ConvBlock(base_channels * 4, base_channels * 8)
        self.up3 = nn.ConvTranspose2d(base_channels * 8, base_channels * 4, 2, stride=2)
        self.dec3 = ConvBlock(base_channels * 8, base_channels * 4)
        self.up2 = nn.ConvTranspose2d(base_channels * 4, base_channels * 2, 2, stride=2)
        self.dec2 = ConvBlock(base_channels * 4, base_channels * 2)
        self.up1 = nn.ConvTranspose2d(base_channels * 2, base_channels, 2, stride=2)
        self.dec1 = ConvBlock(base_channels * 2, base_channels)
        self.out_conv = nn.Conv2d(base_channels, output_channels, 1)
        self.head = nn.Sequential(
            nn.Linear(latent_dim, 128),
            nn.ReLU(inplace=True),
            nn.Linear(128, 2),
        )

    def predict_scalars(self, params: torch.Tensor) -> torch.Tensor:
        """只计算归一化标量；不构造场张量，保留参数梯度。"""
        return self.head(self.param_encoder(params))

    def forward(self, params: torch.Tensor, spatial: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        latent = self.param_encoder(params)
        latent_map = self.latent_to_map(latent)[:, :, None, None]
        latent_map = latent_map.expand(-1, -1, spatial.shape[-2], spatial.shape[-1])
        x = torch.cat([spatial, latent_map], dim=1)
        # 50x80 不能被 8 整除，先补到 56x80，输出后裁回原尺寸。
        pad_h = (8 - x.shape[-2] % 8) % 8
        if pad_h:
            x = F.pad(x, (0, 0, 0, pad_h), mode="replicate")
        e1 = self.enc1(x)
        e2 = self.enc2(F.max_pool2d(e1, 2))
        e3 = self.enc3(F.max_pool2d(e2, 2))
        bridge = self.bridge(F.max_pool2d(e3, 2))
        d3 = self.up3(bridge)
        d3 = self.dec3(torch.cat([d3, e3], dim=1))
        d2 = self.up2(d3)
        d2 = self.dec2(torch.cat([d2, e2], dim=1))
        d1 = self.up1(d2)
        d1 = self.dec1(torch.cat([d1, e1], dim=1))
        field = self.out_conv(d1)[..., : self.output_hw[0], : self.output_hw[1]]
        return field, self.head(latent)
