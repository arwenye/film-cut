"""Bind local previews to the exact edit and restore only the chosen field."""

import re
import shutil

from . import config
from .core import check, data_hash, digest, read, stamp, write
from .media import catalog


def context(p, tl, cfg):
    return data_hash([tl, cfg, digest(p / "edit/catalog.json")])


def set_layer(shot, field, layer, validate):
    if layer is None:
        shot.pop(field, None)
    else:
        validate(layer)
        shot[field] = layer


def load_trial(p, field, trial):
    check(
        re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{6}", trial), "请提供本工程返回的预览编号"
    )
    folder = p / "cache" / field / trial
    return read(folder / "trial.json")


def commit(p, field, trial, stage, validate):
    trial_data = load_trial(p, field, trial)
    variants = trial_data["variants"]
    path = p / "edit/timeline.json"
    tl = read(path)
    before = digest(path)
    check(variants, "预览未选择镜头")
    possible = {"before", "match", "look"} if field == "color" else {"before", "after"}
    changed = 0
    for number, choices in variants.items():
        check(1 <= int(number) <= len(tl["shots"]), "镜头数量已变，请重新预览")
        shot = tl["shots"][int(number) - 1]
        changed += choices[stage] != shot.get(field)
        possible = {k for k in possible if choices[k] == shot.get(field)}
        set_layer(shot, field, choices["before"], validate)
    check(
        possible and context(p, tl, config.project(p)) == trial_data["context"],
        "镜头、配置或素材表已变，旧方案不可套用。请重新预览",
    )
    catalog(p)
    if stage in possible:
        return {"changed": 0}
    for number, choices in variants.items():
        set_layer(tl["shots"][int(number) - 1], field, choices[stage], validate)
    check(digest(path) == before, "镜头表已改变，请重新预览")
    backup = p / "history" / stamp()
    backup.mkdir()
    shutil.copyfile(path, backup / "timeline.json")
    write(backup / f"{field}.json", {"trial": trial, "stage": stage})
    write(path, tl)
    return {
        "changed": changed,
        "review_from": "edit",
        "backup": backup.relative_to(p).as_posix(),
    }
