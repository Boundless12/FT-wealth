"""sporttery 中文名 -> okooo 中文名 别名表。

两站均为竞彩官方命名,但 okooo 用更简写(如 曼城/巴萨/拜仁/比利亚雷),
sporttery 用全称(曼彻斯特城/巴塞罗那/拜仁慕尼黑/比利亚雷亚尔)。
实盘用 sporttery 名显示,查 okooo 库时先经此表映射。

按 league(okooo 联赛名) 分组建队名映射,便于同简称在不同联赛冲突时区分。
此表随新场次/联赛的差异逐步补充。
"""

# sporttery 联赛名 -> okooo 联赛名
LEAGUE_ALIAS = {
    "欧罗巴": "欧联",
    "沙职": "沙特联",
}

# key = sporttery 联赛名, value = {sporttery 队名: okooo 队名}
TEAM_ALIAS = {
    "西甲": {
        "维戈塞尔塔": "塞尔塔",
        "巴塞罗那": "巴萨",
        "毕尔巴鄂竞技": "毕尔巴鄂",
        "桑坦德竞技": "桑坦德",
        "比利亚雷亚尔": "比利亚雷",
    },
    "德甲": {
        "拜仁慕尼黑": "拜仁",
    },
    "法甲": {
        "巴黎圣日尔曼": "巴黎圣曼",
        "巴黎圣日耳曼": "巴黎圣曼",
    },
    "英超": {
        "曼彻斯特城": "曼城",
    },
    "荷甲": {
        "福图纳锡塔德": "福图纳",
    },
    "葡超": {
        "里斯本竞技": "里斯本",
    },
    "英冠": {
        "雷克斯汉姆": "雷克斯",
    },
    "沙职": {
        "利雅得新月": "利雅新月",
        "赛哈特海湾": "赛哈海湾",
    },
    "欧罗巴": {
        "贝尔格莱德红星": "贝红星",
        "安德莱赫特": "安德莱",
        "费伦茨瓦罗斯": "费伦茨",
        "特拉布宗体育": "特拉布宗",
        "阿拉木图凯拉特": "阿拉木图",
    },
}


def resolve_league(league: str) -> str:
    """sporttery 联赛名 -> okooo 联赛名(未命中则原样)。"""
    return LEAGUE_ALIAS.get(league, league)


def resolve_team(league: str, team: str) -> str:
    """sporttery 队名 -> okooo 队名(按 sporttery 联赛名分组,未命中则原样)。"""
    return TEAM_ALIAS.get(league, {}).get(team, team)
