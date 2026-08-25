"""全局配置:路径、联赛映射、数据源 URL、token 读取。

token 一律从环境变量读取,不硬编码、不入库、不进 git。
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = BASE_DIR / "ft_wealth.db"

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
