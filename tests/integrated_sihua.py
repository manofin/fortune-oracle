"""The three natal transformations used in the integrated reading, in 祿/權/科 order."""

# iztro 2.5.8, lib/data/heavenlyStems.js (default natal mutagen table).
NATAL_SIHUA = {
    "甲": ("廉貞", "破軍", "武曲"),
    "乙": ("天機", "天梁", "紫微"),
    "丙": ("天同", "天機", "文昌"),
    "丁": ("太陰", "天同", "天機"),
    "戊": ("貪狼", "太陰", "右弼"),
    "己": ("武曲", "貪狼", "天梁"),
    "庚": ("太陽", "武曲", "太陰"),
    "辛": ("巨門", "太陽", "文曲"),
    "壬": ("天梁", "紫微", "左輔"),
    "癸": ("破軍", "巨門", "太陰"),
}


def assert_iztro_sihua(stem, report):
    """A surviving 權 claim alone could mask a dropped 科 in the work cell."""
    evidence = {entry["id"]: entry for entry in report["evidence"]}
    claims = {section["id"]: section["claims"] for section in report["themes"]}
    for key, star, theme in zip("祿權科", NATAL_SIHUA[stem], ("resources", "work", "work")):
        anchor = f"ziwei.sihua_{key}"
        assert evidence[anchor]["value"] == star, (stem, key)
        assert any(claim["method"] == "ziwei" and anchor in claim["evidence_ids"]
                   for claim in claims[theme]), (stem, key, theme)
