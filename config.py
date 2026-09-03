"""全局配置:路径、联赛映射、数据源 URL、token 读取。

token 一律从环境变量读取,不硬编码、不入库、不进 git。
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = BASE_DIR / "ft_wealth.db"

# 手机看板快照:follow_market.py 抓取后写入, webapp.py 只读该文件对外提供 JSON
DASHBOARD_JSON = BASE_DIR / "output" / "dashboard.json"

# football-data.co.uk 目录代码 -> 联赛英文名(中文名)
LEAGUES = {
    "E0": "Premier League",
    "E1": "Championship",
    "E2": "League One",
    "E3": "League Two",
    "EC": "Conference",
    "D1": "Bundesliga",
    "D2": "Bundesliga 2",
    "SP1": "La Liga",
    "SP2": "Segunda",
    "I1": "Serie A",
    "I2": "Serie B",
    "F1": "Ligue 1",
    "F2": "Ligue 2",
    "N1": "Eredivisie",
    "B1": "Belgium First Division",
    "P1": "Primeira Liga",
    "T1": "Super Lig",
    "G1": "Super League Greece",
    "SC0": "Scottish Premiership",
    "SC1": "Scottish Championship",
}

# football-data.co.uk 历史 CSV 根地址
FOOTBALLDATA_BASE = "https://www.football-data.co.uk/mmz4281"

# football-data.org 赛事代码 -> (中文名, 对应 football-data.co.uk 目录代码或 None)
FOOTBALL_DATA_LEAGUES = {
    "PL":  ("英超", "E0"),
    "PD":  ("西甲", "SP1"),
    "BL1": ("德甲", "D1"),
    "SA":  ("意甲", "I1"),
    "FL1": ("法甲", "F1"),
    "DED": ("荷甲", "N1"),
    "PPL": ("葡超", "P1"),
    "BSA": ("巴甲", None),
    "ELC": ("英冠", "E1"),
}


# okooo 联赛分类:杯赛(淘汰赛/分组赛/锦标赛,无积分榜) vs 国内联赛(有积分榜)。
# 用于 is_cup_match:杯赛屏蔽埃罗(埃罗依赖联赛积分,无积分榜时不适用)。
LEAGUE_TYPE = {
    # 国内联赛(有积分榜)
    "英超": "league", "西甲": "league", "意甲": "league", "德甲": "league",
    "英冠": "league", "英甲": "league", "法甲": "league", "法乙": "league",
    "荷甲": "league", "荷乙": "league", "葡超": "league", "德乙": "league",
    "瑞典超": "league", "挪超": "league", "芬超": "league", "美职": "league",
    "澳超": "league", "J联赛": "league", "J2联赛": "league", "K联赛": "league",
    "沙特联": "league", "巴西甲": "league",
    # 杯赛(无积分榜)
    "欧冠": "cup", "欧联": "cup", "欧协联": "cup", "欧国联": "cup",
    "世欧预": "cup", "世亚预": "cup", "世南美预": "cup", "世外附加赛": "cup",
    "世界杯": "cup", "世俱杯": "cup", "2024洲际杯": "cup", "洲际杯": "cup",
    "亚冠": "cup", "亚冠杯": "cup", "亚冠乙": "cup", "亚协杯": "cup", "亚奥赛": "cup",
    "足总杯": "cup", "英联杯": "cup", "英锦赛": "cup",
    "德国杯": "cup", "法国杯": "cup", "荷兰杯": "cup", "意大利杯": "cup",
    "葡萄牙杯": "cup", "国王杯": "cup", "巴西杯": "cup", "韩足总杯": "cup",
    "天皇杯": "cup", "日联杯": "cup", "挪威杯": "cup",
    "非洲杯": "cup", "金杯赛": "cup", "解放者杯": "cup",
    "U20世界杯": "cup", "U20亚洲杯": "cup", "U21欧洲杯": "cup",
    "女足亚洲杯": "cup", "女足东亚杯": "cup", "东亚杯": "cup",
    "西超杯": "cup", "意超杯": "cup", "德超杯": "cup",
    "社区盾杯": "cup", "欧洲超级杯": "cup", "FIFA系列赛": "cup", "友谊赛": "cup",
}


def is_cup_league(league: str) -> bool:
    """联赛是否杯赛(无积分榜);未知联赛按国内联赛处理(保守启用埃罗)。"""
    return LEAGUE_TYPE.get(league, "league") == "cup"


# 杯赛族:同族杯赛的球队历史跨联赛归并(球队在同族内跨联赛流动,如 欧冠↔欧联↔欧协联)。
# 族内按队名聚合历史重建 state/h2h/prior_pts,避免「fixture 在欧联但历史在欧冠」漏数。
CUP_FAMILIES = {
    "欧战族": ["欧冠", "欧联", "欧协联"],
}

# league -> 族名 反向索引
_LEAGUE_FAMILY = {lg: fam for fam, lgs in CUP_FAMILIES.items() for lg in lgs}


def cup_family(league: str):
    """联赛所属杯赛族名;不属于任何族返回 None。"""
    return _LEAGUE_FAMILY.get(league)


# 国内联赛强度分档(P2 联赛强度先验,手动粗分 0~3,0=弱/未知)。
# 用于杯赛场次:两队国内联赛强度差注入主题实力分,缓解强队被低估。
LEAGUE_STRENGTH = {
    "英超": 3, "西甲": 3, "德甲": 3, "意甲": 3,
    "法甲": 2, "葡超": 2, "荷甲": 2, "巴西甲": 2,
    "英冠": 1, "德乙": 1, "美职": 1, "沙特联": 1, "J联赛": 1, "K联赛": 1,
    "英甲": 0, "瑞典超": 0, "挪超": 0, "芬超": 0, "澳超": 0,
    "J2联赛": 0, "法乙": 0, "荷乙": 0,
}


def league_strength(league: str) -> float:
    """国内联赛强度档位(0~3);未知/杯赛联赛返回 0。"""
    return LEAGUE_STRENGTH.get(league, 0.0)


def season_code(start_year: int) -> str:
    """起年 2023 -> '2324'"""
    return f"{start_year % 100:02d}{(start_year + 1) % 100:02d}"


def seasons_from(start_year: int, end_year: int) -> list:
    """生成 [start_year, end_year) 的赛季码列表,如 2009..2024 -> ['0910', ..., '2324']"""
    return [season_code(y) for y in range(start_year, end_year)]


# 默认回测赛季:2009-10 起(该段起 Bet365 赔率覆盖较全),至 2024-25
DEFAULT_SEASONS = seasons_from(2009, 2025)


def get_football_data_token() -> str:
    """football-data.org 免费版 token,从环境变量读取。"""
    token = os.environ.get("FOOTBALL_DATA_TOKEN")
    if not token:
        raise RuntimeError("未设置环境变量 FOOTBALL_DATA_TOKEN")
    return token
