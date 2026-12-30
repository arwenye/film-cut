"""Bind local previews to the exact edit and restore only the chosen field."""

import re
import shutil
from copy import deepcopy

from . import config
from .core import check, data_hash, digest, input_hashes, read, stamp, write
from .media import catalog


def context(p, tl, cfg):
    return data_hash([tl, cfg, digest(p / "edit/catalog.json")])


def screen_context(p):
    hashes = input_hashes(p, "screen", config.project(p))
    check(hashes is not None, "请检查配乐、字幕与混音文件")
    return data_hash(hashes)


TRIM_KEYS = ("in", "dur", "audio_in", "transition")


def trim_fields(shot):
    return {k: shot[k] for k in TRIM_KEYS if k in shot}


def set_layer(shot, field, layer, validate):
    if field == "trim":
        check(set(layer) <= set(TRIM_KEYS), "局部精剪字段异常")
        for key in TRIM_KEYS:
            shot.pop(key, None)
        shot.update(layer)
        return
    if field == "sync":
        if layer is None:
            shot.pop("sync", None)
            shot.pop("audio_id", None)
        else:
            check(set(layer) == {"audio_id", "sync"}, "同步字段有误")
            shot.update(layer)
    elif layer is None:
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
    if field == "transition" and "extend" in trial_data:
        from . import ripple

        return ripple.commit(p, trial, trial_data, stage)
    variants = trial_data["variants"]
    if field == "transition" and trial_data.get("trim"):
        field = "trim"
    if "screen" in trial_data and stage != "before":
        check(
            screen_context(p) == trial_data["screen"],
            "配乐、字幕或包装有变，请重新预览",
        )
    path = p / "edit/timeline.json"
    tl = read(path)
    before = digest(path)
    check(variants, "预览未选择镜头")
    possible = {"before", "match", "look"} if field == "color" else {"before", "after"}
    changed = 0
    for number, choices in variants.items():
        check(1 <= int(number) <= len(tl["shots"]), "镜头数量已变，请重新预览")
        shot = tl["shots"][int(number) - 1]
        actual = trim_fields(shot) if field == "trim" else shot.get(field)
        if field == "sync":
            actual = {
                k: shot[k] for k in ("audio_id", "sync", "audio_in") if k in shot
            } or None
        changed += choices[stage] != actual
        possible = {k for k in possible if choices[k] == actual}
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
    if field in ("sync", "trim", "still_frame"):
        from .edit import plan

        plan(p, trial=deepcopy(tl))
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
