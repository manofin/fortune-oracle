"""Additional natal markers and target-date periods for private reports."""

_CHANGES = dict(lu="화록", quan="화권", ke="화과", ji="화기")
_OFFSETS = {1: 0, 2: -4, 3: -5, 4: -2, 5: 2}
_CYCLES = """
长生 長生 장생 沐浴 沐浴 목욕 冠带 冠帶 관대 临官 臨官 임관 帝旺 帝旺 제왕 衰 衰 쇠
病 病 병 死 死 사 墓 墓 묘 绝 絕 절 胎 胎 태 养 養 양
博士 博士 박사 力士 力士 역사 青龙 青龍 청룡 小耗 小耗 소모 将军 將軍 장군 奏书 奏書 주서
飞廉 飛廉 비렴 喜神 喜神 희신 病符 病符 병부 大耗 大耗 대모 伏兵 伏兵 복병 官府 官府 관부
将星 將星 장성 攀鞍 攀鞍 반안 岁驿 歲驛 세역 息神 息神 식신 华盖 華蓋 화개 劫煞 劫煞 겁살
灾煞 災煞 재살 天煞 天煞 천살 指背 指背 지배 咸池 咸池 함지 月煞 月煞 월살 亡神 亡神 망신
岁建 歲建 세건 晦气 晦氣 회기 丧门 喪門 상문 贯索 貫索 관색 官符 官符 관부 龙德 龍德 용덕
白虎 白虎 백호 天德 天德 천덕 吊客 吊客 조객
""".split()
_NAMES = {s: (h, k) for s, h, k in zip(*[iter(_CYCLES)] * 3, strict=True)}


def build_ziwei_palace_extras(ziwei_raw):
    result = {}
    for index, extra in ziwei_raw.get("palace_extras", {}).items():
        row = {"adjective_stars": extra["adjective_stars"]}
        for key in ("changsheng12", "boshi12", "jiangqian12", "suiqian12"):
            name = ziwei_raw[key][index] if key == "changsheng12" else extra[key]
            hanja, korean = _NAMES[name]
            row[key] = dict(hanja=hanja, korean=korean)
        result[index] = row
    return result


def build_ziwei_period_overlay(ziwei_raw, palaces, reference_date):
    h = ziwei_raw.get("horoscope") or {}
    if h.get("target_date") != str(reference_date) or not h.get("yearly") or not palaces:
        return {}
    by_index = {p["branch_index"]: p for p in palaces}
    locations = {}
    for p in palaces:
        for star in [s["korean"] for s in p["main_stars"]] + (p.get("aux_stars") or []):
            locations[star] = p["name"]

    def period(data):
        changes = [dict(label=label, star=star, palace=locations.get(star))
                   for label, star in zip(_CHANGES.values(), data["mutagen"], strict=True)]
        return dict(data, palace=by_index[data["index"]]["name"], sihua=changes)

    yearly = period(h["yearly"])
    decadal = ziwei_raw["decadal_sihua"].get(str(h["decadal_index"]), {}).get("sihua", {})
    overlay = [dict(**item, decadal_label=_CHANGES[key], decadal_star=value["star"])
               for item in yearly["sihua"] for key, value in decadal.items()
               if item["palace"] and item["palace"] == locations.get(value["star"])]
    age = h["nominal_age"]
    child = None
    if age in _OFFSETS and age < ziwei_raw["daxian"][0]["range"][0]:
        index = (ziwei_raw["ming_gong"]["index"] + _OFFSETS[age]) % 12
        child = dict(is_childhood=True, nominal_age=age, index=index, palace=by_index[index]["name"],
                     branch=by_index[index]["branch"], notice="첫 대한 전에는 동한의 궁을 참고합니다.")
    return dict(reference_date=str(reference_date), yearly=yearly, monthly=period(h["monthly"]),
                decadal_ganzhi=h["decadal_ganzhi"], overlay=overlay, childhood_period=child)
