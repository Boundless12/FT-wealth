"""中英文队名映射(手工维护)。

- 英文名以 football-data.org 返回为准(精确匹配,避免拼写误差)。
- 中文名以 sporttery 竞彩实际返回为准,一个英文名可挂多个中文别名。
- 当前覆盖五大联赛(PL/PD/BL1/SA/FL1);欧冠(CL)因资格赛不在 football-data.org
  免费版内,暂缓。
"""
import re

# sporttery 中文联赛名 -> football-data.org 赛事代码
LEAGUE_ZH = {
    "英超": "PL",
    "西甲": "PD",
    "德甲": "BL1",
    "意甲": "SA",
    "法甲": "FL1",
    "荷甲": "DED",
    "葡超": "PPL",
    "英冠": "ELC",
    "巴甲": "BSA",
}

# {league_code: {中文名: 英文名, 别名: 英文名, ...}}
NAME_MAP = {
    "PL": {
        "阿森纳": "Arsenal FC",
        "阿斯顿维拉": "Aston Villa FC",
        "伯恩茅斯": "AFC Bournemouth",
        "布伦特福德": "Brentford FC",
        "布莱顿": "Brighton & Hove Albion FC",
        "布赖顿": "Brighton & Hove Albion FC",
        "切尔西": "Chelsea FC",
        "考文垂": "Coventry City FC",
        "水晶宫": "Crystal Palace FC",
        "埃弗顿": "Everton FC",
        "富勒姆": "Fulham FC",
        "赫尔城": "Hull City AFC",
        "伊普斯维奇": "Ipswich Town FC",
        "利兹联": "Leeds United FC",
        "利物浦": "Liverpool FC",
        "曼彻斯特城": "Manchester City FC",
        "曼城": "Manchester City FC",
        "曼彻斯特联": "Manchester United FC",
        "曼联": "Manchester United FC",
        "纽卡斯尔联": "Newcastle United FC",
        "纽卡斯尔": "Newcastle United FC",
        "诺丁汉森林": "Nottingham Forest FC",
        "桑德兰": "Sunderland AFC",
        "托特纳姆热刺": "Tottenham Hotspur FC",
        "热刺": "Tottenham Hotspur FC",
    },
    "PD": {
        "阿拉维斯": "Deportivo Alavés",
        "毕尔巴鄂竞技": "Athletic Club",
        "毕尔巴鄂": "Athletic Club",
        "马德里竞技": "Club Atlético de Madrid",
        "马竞": "Club Atlético de Madrid",
        "巴塞罗那": "FC Barcelona",
        "巴萨": "FC Barcelona",
        "塞尔塔": "RC Celta de Vigo",
        "维戈塞尔塔": "RC Celta de Vigo",
        "拉科鲁尼亚": "RC Deportivo La Coruña",
        "埃尔切": "Elche CF",
        "西班牙人": "RCD Espanyol de Barcelona",
        "赫塔费": "Getafe CF",
        "赫塔菲": "Getafe CF",
        "莱万特": "Levante UD",
        "马拉加": "Málaga CF",
        "奥萨苏纳": "CA Osasuna",
        "巴列卡诺": "Rayo Vallecano de Madrid",
        "皇家贝蒂斯": "Real Betis Balompié",
        "皇家马德里": "Real Madrid CF",
        "皇马": "Real Madrid CF",
        "桑坦德竞技": "Real Racing Club de Santander",
        "桑坦德": "Real Racing Club de Santander",
        "皇家社会": "Real Sociedad de Fútbol",
        "塞维利亚": "Sevilla FC",
        "巴伦西亚": "Valencia CF",
        "瓦伦西亚": "Valencia CF",
        "比利亚雷亚尔": "Villarreal CF",
        "维拉利尔": "Villarreal CF",
    },
    "BL1": {
        "拜仁慕尼黑": "FC Bayern München",
        "拜仁": "FC Bayern München",
        "多特蒙德": "Borussia Dortmund",
        "门兴格拉德巴赫": "Borussia Mönchengladbach",
        "门兴": "Borussia Mönchengladbach",
        "法兰克福": "Eintracht Frankfurt",
        "奥格斯堡": "FC Augsburg",
        "沙尔克04": "FC Schalke 04",
        "沙尔克": "FC Schalke 04",
        "科隆": "1. FC Köln",
        "美因茨": "1. FSV Mainz 05",
        "柏林联合": "1. FC Union Berlin",
        "汉堡": "Hamburger SV",
        "霍芬海姆": "TSG 1899 Hoffenheim",
        "勒沃库森": "Bayer 04 Leverkusen",
        "莱比锡红牛": "RB Leipzig",
        "莱比锡": "RB Leipzig",
        "弗赖堡": "SC Freiburg",
        "弗莱堡": "SC Freiburg",
        "帕德博恩": "SC Paderborn 07",
        "埃弗斯堡": "SV 07 Elversberg",
        "斯图加特": "VfB Stuttgart",
        "云达不来梅": "SV Werder Bremen",
        "不莱梅": "SV Werder Bremen",
        "不来梅": "SV Werder Bremen",
    },
    "SA": {
        "AC米兰": "AC Milan",
        "米兰": "AC Milan",
        "蒙扎": "AC Monza",
        "佛罗伦萨": "ACF Fiorentina",
        "亚特兰大": "Atalanta BC",
        "博洛尼亚": "Bologna FC 1909",
        "卡利亚里": "Cagliari Calcio",
        "科莫": "Como 1907",
        "国际米兰": "FC Internazionale Milano",
        "国米": "FC Internazionale Milano",
        "弗罗西诺内": "Frosinone Calcio",
        "热那亚": "Genoa CFC",
        "尤文图斯": "Juventus FC",
        "尤文": "Juventus FC",
        "拉齐奥": "SS Lazio",
        "那不勒斯": "SSC Napoli",
        "帕尔马": "Parma Calcio 1913",
        "罗马": "AS Roma",
        "萨索洛": "US Sassuolo Calcio",
        "都灵": "Torino FC",
        "乌迪内斯": "Udinese Calcio",
        "莱切": "US Lecce",
        "威尼斯": "Venezia FC",
    },
    "FL1": {
        "昂热": "Angers SCO",
        "欧塞尔": "AJ Auxerre",
        "洛里昂": "FC Lorient",
        "勒阿弗尔": "Le Havre AC",
        "勒芒": "Le Mans FC",
        "里尔": "Lille OSC",
        "里昂": "Olympique Lyonnais",
        "马赛": "Olympique de Marseille",
        "摩纳哥": "AS Monaco FC",
        "尼斯": "OGC Nice",
        "巴黎FC": "Paris FC",
        "巴黎圣日耳曼": "Paris Saint-Germain FC",
        "巴黎": "Paris Saint-Germain FC",
        "朗斯": "Racing Club de Lens",
        "斯特拉斯堡": "RC Strasbourg Alsace",
        "布雷斯特": "Stade Brestois 29",
        "雷恩": "Stade Rennais FC 1901",
        "图卢兹": "Toulouse FC",
        "特鲁瓦": "ES Troyes AC",
    },
    "DED": {
        "阿贾克斯": "AFC Ajax",
        "海牙": "ADO Den Haag",
        "阿尔克马尔": "AZ",
        "费耶诺德": "Feyenoord Rotterdam",
        "福图纳锡塔德": "Fortuna Sittard",
        "格罗宁根": "FC Groningen",
        "特温特": "FC Twente '65",
        "乌德勒支": "FC Utrecht",
        "前进之鹰": "Go Ahead Eagles",
        "奈梅亨": "NEC",
        "兹沃勒": "PEC Zwolle",
        "PSV埃因霍温": "PSV",
        "埃因霍温": "PSV",
        "坎布尔": "SC Cambuur-Leeuwarden",
        "海伦芬": "SC Heerenveen",
        "SBV精英": "SBV Excelsior",
        "埃克塞尔西奥": "SBV Excelsior",
        "鹿特丹斯巴达": "Sparta Rotterdam",
        "泰尔斯达": "Telstar 1963",
        "威廉二世": "Willem II Tilburg",
    },
    "PPL": {
        "维塞乌学院": "Académico de Viseu FC",
        "卡萨皮亚": "Casa Pia AC",
        "国民": "CD Nacional",
        "葡萄牙国民": "CD Nacional",
        "圣克拉拉": "CD Santa Clara",
        "阿马多拉之星": "CF Estrela da Amadora",
        "埃斯特雷拉": "CF Estrela da Amadora",
        "法马利康": "FC Famalicão",
        "阿尔韦卡": "FC Alverca",
        "阿罗卡": "FC Arouca",
        "波尔图": "FC Porto",
        "埃斯托里尔": "GD Estoril Praia",
        "吉维森特": "Gil Vicente FC",
        "马里迪莫": "CS Marítimo",
        "摩里伦斯": "Moreirense FC",
        "里奥阿维": "Rio Ave FC",
        "本菲卡": "Sport Lisboa e Benfica",
        "里斯本竞技": "Sporting Clube de Portugal",
        "葡萄牙体育": "Sporting Clube de Portugal",
        "布拉加": "Sporting Clube de Braga",
        "吉马良斯": "Vitória SC",
    },
    "ELC": {
        "伯明翰": "Birmingham City FC",
        "布莱克本": "Blackburn Rovers FC",
        "博尔顿": "Bolton Wanderers FC",
        "布里斯托尔城": "Bristol City FC",
        "伯恩利": "Burnley FC",
        "加的夫城": "Cardiff City FC",
        "卡迪夫城": "Cardiff City FC",
        "查尔顿": "Charlton Athletic FC",
        "德比郡": "Derby County FC",
        "林肯城": "Lincoln City FC",
        "米德尔斯堡": "Middlesbrough FC",
        "米尔沃尔": "Millwall FC",
        "诺维奇": "Norwich City FC",
        "朴茨茅斯": "Portsmouth FC",
        "普雷斯顿": "Preston North End FC",
        "女王公园巡游者": "Queens Park Rangers FC",
        "QPR": "Queens Park Rangers FC",
        "谢菲尔德联": "Sheffield United FC",
        "南安普顿": "Southampton FC",
        "斯托克城": "Stoke City FC",
        "斯旺西": "Swansea City AFC",
        "沃特福德": "Watford FC",
        "西布罗姆维奇": "West Bromwich Albion FC",
        "西布朗": "West Bromwich Albion FC",
        "西汉姆联": "West Ham United FC",
        "狼队": "Wolverhampton Wanderers FC",
        "伍尔弗汉普顿": "Wolverhampton Wanderers FC",
        "雷克瑟姆": "Wrexham AFC",
    },
    "BSA": {
        "巴拉纳竞技": "CA Paranaense",
        "米内罗竞技": "CA Mineiro",
        "巴伊亚": "EC Bahia",
        "维多利亚": "EC Vitória",
        "博塔弗戈": "Botafogo FR",
        "沙佩科恩斯": "Chapecoense AF",
        "雷默": "Clube do Remo",
        "科里蒂巴": "Coritiba FBC",
        "弗拉门戈": "CR Flamengo",
        "瓦斯科达伽马": "CR Vasco da Gama",
        "克鲁塞罗": "Cruzeiro EC",
        "弗鲁米嫩塞": "Fluminense FC",
        "格雷米奥": "Grêmio FBPA",
        "米拉索尔": "Mirassol FC",
        "布拉干蒂诺红牛": "RB Bragantino",
        "布拉甘蒂诺": "RB Bragantino",
        "桑托斯": "Santos FC",
        "科林蒂安": "SC Corinthians Paulista",
        "巴西国际": "SC Internacional",
        "国际": "SC Internacional",
        "帕尔梅拉斯": "SE Palmeiras",
        "圣保罗": "São Paulo FC",
    },
}


def normalize(name: str) -> str:
    """去空白、转小写,用于模糊回退匹配。"""
    if not name:
        return ""
    return re.sub(r"\s+", "", name).lower()


# 归一化索引:code -> normalized中文 -> 英文
_NORM = {
    code: {normalize(zh): en for zh, en in m.items()}
    for code, m in NAME_MAP.items()
}


def league_code(league_zh: str):
    return LEAGUE_ZH.get((league_zh or "").strip())


def lookup_en(league_zh: str, zh_name: str):
    """中文名 -> 英文名;先精确后归一化,查不到返回 None。"""
    code = league_code(league_zh)
    if not code or not zh_name:
        return None
    zh = zh_name.strip()
    m = NAME_MAP[code]
    if zh in m:
        return m[zh]
    return _NORM[code].get(normalize(zh))


# 全局中文名 -> (league_code, english_name),用于杯赛/未知联赛场次按队名反查归属联赛。
_TEAM_INDEX = {}
for _code, _m in NAME_MAP.items():
    for _zh, _en in _m.items():
        _TEAM_INDEX.setdefault(_zh, (_code, _en))
        _TEAM_INDEX.setdefault(normalize(_zh), (_code, _en))


def lookup_team(zh_name: str):
    """中文队名 -> (league_code, english_name),跨所有联赛反查;查不到返回 None。"""
    zh = (zh_name or "").strip()
    if not zh:
        return None
    return _TEAM_INDEX.get(zh) or _TEAM_INDEX.get(normalize(zh))
