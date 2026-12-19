#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""schools.py —— 多校档案（学校画像）

同一套「校园乐跑（lptiyu）」平台下，换学校只变这几样：
  * school_id（登录、跑区、成绩都挂它）
  * host（个别校区分域名，如 api3 / api2）
  * 小程序 appid（只影响 Referer 指纹，不改协议）
  * 可选：AES/SIGN 密钥（同平台同版本基本一致；异平台才需要换）
所以实现成「档案」而不是硬编码：`--school <slug>` 或 `--school-id <id>` 取值，
未收录的学校用 discover_school.py 现场认领。

用法:
    from schools import registry, SchoolProfile
    prof = registry.resolve(school="hubeishengmao")     # 或 resolve(school_id=1234)
    prof.host, prof.school_id, prof.referer, prof.keys()
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

REGISTRY_PATH = Path(os.environ.get("LEPAO_SCHOOLS",
                                    Path(__file__).with_name("schools.json")))
DEFAULT_HOST = os.environ.get("LEPAO_HOST", "api3.lptiyu.com")
DEFAULT_APPID = "wxb2043232183dac7f"


@dataclass
class SchoolProfile:
    """一所学校的全部可变点。字段对齐真实请求里会变的东西。"""
    slug: str                       # 短名，命令行用
    name: str                       # 中文校名
    school_id: int                  # 平台侧学校 id（登录/跑区/成绩的锚）
    host: str = DEFAULT_HOST        # v3 主 API 域名
    base: str = "/v3/api.php"       # 主 API 前缀
    h5_base: str = "/bdlp_h5_fitness_test/public/index.php"
    appid: str = DEFAULT_APPID      # 小程序 appid（Referer 用）
    referer_tpl: str = "https://servicewechat.com/{appid}/13/page-frame.html"
    term_id: int = 1                # 学期 id（beforeRun 会用真实值覆盖）
    distance_km: float = 3.0        # 默认跑量，别超过学校上限
    aes_key: str = ""               # 留空 = 用 protocol 默认（同平台通用）
    aes_iv: str = ""
    sign_key: str = ""
    verified: bool = False          # 是否已用真实账号跑通过
    notes: str = ""

    # ------------------------------------------------------------------
    @property
    def referer(self) -> str:
        return self.referer_tpl.format(appid=self.appid)

    @property
    def api(self) -> str:
        return self.base.rstrip("/")

    def keys(self) -> dict:
        return {k: getattr(self, k) for k in ("aes_key", "aes_iv", "sign_key") if getattr(self, k)}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "SchoolProfile":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


class Registry:
    def __init__(self, path: Path = REGISTRY_PATH):
        self.path = Path(path)
        self.schools: list[SchoolProfile] = []
        self.load()

    # ------------------------------------------------------------------
    def load(self):
        if not self.path.exists():
            self.schools = list(BUILTIN)
            return
        try:
            raw = json.loads(self.path.read_text("utf-8"))
        except Exception:
            self.schools = list(BUILTIN)
            return
        items = raw.get("schools", raw) if isinstance(raw, dict) else raw
        self.schools = [SchoolProfile.from_dict(x) for x in items]
        if not self.schools:
            self.schools = list(BUILTIN)

    def save(self):
        payload = {"version": 1,
                   "note": "校园乐跑多校档案；verified=true 表示已用真实账号验证",
                   "schools": [s.to_dict() for s in self.schools]}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")

    # ------------------------------------------------------------------
    def resolve(self, school: str = "", school_id: int | None = None) -> SchoolProfile:
        """slug / 中文名 / id 三选一。找不到就抛 KeyError 并给候选。"""
        if school_id is not None:
            for s in self.schools:
                if s.school_id == school_id:
                    return s
            return SchoolProfile(slug=f"school-{school_id}", name=f"未收录({school_id})",
                                 school_id=school_id)
        key = (school or "").strip().lower()
        for s in self.schools:
            if key in (s.slug.lower(), s.name.lower(), str(s.school_id)):
                return s
        raise KeyError(f"未收录的学校 {school!r}；候选: "
                       + ", ".join(f"{s.slug}={s.school_id}" for s in self.schools))

    def upsert(self, prof: SchoolProfile) -> SchoolProfile:
        for i, s in enumerate(self.schools):
            if s.slug == prof.slug or s.school_id == prof.school_id:
                self.schools[i] = prof
                self.save()
                return prof
        self.schools.append(prof)
        self.save()
        return prof

    def add(self, school_id: int, slug: str = "", name: str = "", **kw) -> SchoolProfile:
        prof = SchoolProfile(school_id=school_id, slug=slug or f"school-{school_id}",
                             name=name or f"未收录({school_id})", **kw)
        return self.upsert(prof)


# 同平台已知档案（verified 只标真跑通过的）
BUILTIN: tuple[SchoolProfile, ...] = (
    SchoolProfile(slug="ctbu", name="重庆工商大学", school_id=837,
                  notes="早期样板档案，来自 h5api 默认值；本次已确认不是用户目标校"),
    SchoolProfile(slug="hbsm", name="湖北商贸学院", school_id=0,
                  distance_km=2.0, verified=False,
                  notes="目标校；school_id 待用真实账号认领（discover_school.py）"),
)

registry = Registry()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="查看/新增学校档案")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--add", type=int, metavar="SCHOOL_ID")
    ap.add_argument("--slug", default="")
    ap.add_argument("--name", default="")
    ap.add_argument("--host", default=DEFAULT_HOST)
    a = ap.parse_args()
    if a.add is not None:
        p = registry.add(a.add, slug=a.slug, name=a.name, host=a.host)
        print("已写入:", p.slug, p.school_id, p.name, "→", registry.path if hasattr(registry,'path') else REGISTRY_PATH)
    for s in registry.schools:
        print(f"{s.slug:10} id={s.school_id:<6} {s.name:14} host={s.host:18} "
              f"verified={'Y' if s.verified else 'N'} {s.notes[:30]}")