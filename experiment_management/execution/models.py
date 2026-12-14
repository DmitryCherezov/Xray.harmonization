"""Модель из параметров конфига и Lightning-модуль бинарной классификации.

Все значения, влияющие на результат, передаются явно из объектов параметров
(правило 14). ``eps`` PEAN и внутренние параметры ResNet остаются в коде
(``config_summary.md``, «Что в блок не входит»).
"""

from __future__ import annotations

from typing import Any

import lightning as L
import numpy as np
import torch
import torch.nn as nn

from experiment_management.config.blocks import (
    LossConfig,
    ModelConfig,
    OptimizerConfig,
    SchedulerConfig,
)

MONITOR_MODES = {"val_loss": "min", "val_auc": "max"}
# Архитектуры из pean_resnet.py (каркас ResNet); остальные pean_* — из pean.py.
RESNET_FAMILY = ("pean_resnet", "pean_resnext", "pean_wide_resnet")


def build_model(config: ModelConfig) -> nn.Module:
    """Архитектура по ``model`` конфига; веса ``scratch`` — случайная инициализация по текущему сиду."""
    from utils.models import ModelCatalog

    if config.weights != "scratch":
        # Чтение весов из папки pretrained не реализовано (todo 6); скачивать нельзя.
        raise NotImplementedError(f"веса {config.weights}: чтение из папки pretrained ещё не сделано (todo 6)")
    kwargs: dict[str, Any] = {
        "in_channels": config.in_channels,
        "aggregation": config.aggregation,
        "evidence_threshold": config.evidence_threshold,
    }
    if config.aggregation == "topk":
        kwargs["top_k"] = config.top_k
    # При gap параметр top_k моделью не используется и на результат не влияет.
    if config.name.startswith(RESNET_FAMILY):
        return ModelCatalog().create(config.name, pretrained=False, progress=False, **kwargs)
    return ModelCatalog().create(config.name, **kwargs)


def determinism_for(config: ModelConfig) -> bool | str:
    """``True`` для PEAN; ``"warn"`` для ResNet-каркасов: у ``adaptive_avg_pool2d`` на CUDA нет
    детерминированного обратного прохода (правило 20)."""
    return "warn" if config.name.startswith(RESNET_FAMILY) else True


def flatten_logits(output: torch.Tensor) -> torch.Tensor:
    if output.ndim == 2 and output.shape[1] == 1:
        return output[:, 0]
    if output.ndim == 1:
        return output
    raise ValueError(f"модель должна возвращать [batch] или [batch, 1], получено {tuple(output.shape)}")


def safe_auc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    from sklearn.metrics import roc_auc_score

    if np.unique(labels).size < 2:
        return None
    return float(roc_auc_score(labels, scores))


class BinaryClassifier(L.LightningModule):
    """Один logit на снимок; BCE с ``pos_weight``; Adam/SGD; ReduceLROnPlateau или постоянный шаг."""

    def __init__(
        self,
        model: nn.Module,
        model_config: dict,
        optimizer: dict,
        scheduler: dict,
        loss: dict,
        monitor: str,
    ) -> None:
        super().__init__()
        self.model = model
        self.optimizer_config = optimizer
        self.scheduler_config = scheduler
        self.monitor = monitor
        pos_weight = loss["pos_weight"]
        if pos_weight == "none":
            self.criterion = nn.BCEWithLogitsLoss()
        else:
            self.criterion = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([float(pos_weight)], dtype=torch.float32))
        self._val_logits: list[torch.Tensor] = []
        self._val_labels: list[torch.Tensor] = []
        self.save_hyperparameters(ignore=["model"])

    @classmethod
    def from_configs(
        cls,
        model: nn.Module,
        model_config: ModelConfig,
        optimizer: OptimizerConfig | None,
        scheduler: SchedulerConfig | None,
        loss: LossConfig | None,
        monitor: str,
    ) -> BinaryClassifier:
        return cls(
            model=model,
            model_config=model_config.to_dict(),
            optimizer={} if optimizer is None else optimizer.to_dict(),
            scheduler={} if scheduler is None else scheduler.to_dict(),
            loss={"pos_weight": "none"} if loss is None else loss.to_dict(),
            monitor=monitor,
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return flatten_logits(self.model(x))

    def training_step(self, batch, batch_idx: int) -> torch.Tensor:
        images, targets, _ = batch
        loss = self.criterion(self(images), targets.float())
        self.log("train_loss", loss, on_step=False, on_epoch=True, batch_size=len(targets))
        return loss

    def on_validation_epoch_start(self) -> None:
        self._val_logits.clear()
        self._val_labels.clear()

    def validation_step(self, batch, batch_idx: int) -> None:
        images, targets, _ = batch
        logits = self(images)
        loss = self.criterion(logits, targets.float())
        self._val_logits.append(logits.detach().cpu())
        self._val_labels.append(targets.detach().cpu())
        self.log("val_loss", loss, on_step=False, on_epoch=True, batch_size=len(targets))

    def on_validation_epoch_end(self) -> None:
        if not self._val_labels:
            return
        labels = torch.cat(self._val_labels).numpy().astype(int)
        logits = torch.cat(self._val_logits).numpy()
        auc = safe_auc(labels, logits)
        # val_auc пишется всегда (nan при одном классе), чтобы остановка по нему не падала молча.
        self.log("val_auc", float("nan") if auc is None else auc)

    def predict_step(self, batch, batch_idx: int, dataloader_idx: int = 0):
        images, _, indices = batch
        return indices, self(images)

    def configure_optimizers(self):
        name = self.optimizer_config["name"]
        if name == "adam":
            optimizer = torch.optim.Adam(
                self.parameters(),
                lr=self.optimizer_config["learning_rate"],
                weight_decay=self.optimizer_config["weight_decay"],
            )
        elif name == "sgd":
            optimizer = torch.optim.SGD(
                self.parameters(),
                lr=self.optimizer_config["learning_rate"],
                momentum=self.optimizer_config["momentum"],
                weight_decay=self.optimizer_config["weight_decay"],
            )
        else:
            raise ValueError(f"неизвестный оптимизатор {name}")
        if self.scheduler_config["name"] == "none":
            return optimizer
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimizer,
            mode=MONITOR_MODES[self.monitor],
            factor=self.scheduler_config["factor"],
            patience=self.scheduler_config["patience"],
            min_lr=self.scheduler_config["min_lr"],
        )
        return {
            "optimizer": optimizer,
            "lr_scheduler": {"scheduler": scheduler, "monitor": self.monitor, "interval": "epoch", "frequency": 1},
        }


def load_classifier(checkpoint_file, model_config: ModelConfig) -> nn.Module:
    """Модель из конфига запуска с весами ``checkpoint["state_dict"]`` (правило 19, не ``load_from_checkpoint``)."""
    checkpoint = torch.load(checkpoint_file, map_location="cpu", weights_only=False)
    state = checkpoint["state_dict"]
    model = build_model(model_config)
    prefix = "model."
    model_state = {key[len(prefix):]: value for key, value in state.items() if key.startswith(prefix)}
    model.load_state_dict(model_state, strict=True)
    model.eval()
    return model
