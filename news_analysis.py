"""Classify news metadata and extract facts for the feed, tracker and exports."""

import math
import re
import unicodedata
from datetime import datetime


def pattern(expression):
    return re.compile(expression, re.I)


TOPICS = {
    "construction": "Строительство",
    "advanced": "ММР и передовые реакторы",
    "reactors": "Реакторы и эксплуатация",
    "fuel": "Топливный цикл",
    "back_end": "Отходы и вывод из эксплуатации",
    "safety": "Безопасность и регулирование",
    "economy": "Рынки и экономика",
    "digital": "Цифровизация и ИИ",
    "technology": "Наука и технологии",
}

REGIONS = {
    "russia-cis": "Россия и СНГ",
    "asia": "Азия",
    "africa": "Африка",
    "europe": "Европа",
    "americas": "Америка",
    "oceania": "Океания",
}

COUNTRIES = {
    "Россия": ("russia-cis", r"росси[ияй]|\brussia(?:n)?\b"),
    "Беларусь": ("russia-cis", r"белару[сш]|белорус|belarus"),
    "Казахстан": ("russia-cis", r"казахстан|kazakhstan"),
    "Узбекистан": ("russia-cis", r"узбекистан|uzbekistan"),
    "Армения": ("russia-cis", r"армени[ияи]|armenia"),
    "Китай": ("asia", r"\bchin(?:a|ese)\b|\bcgnp?\b|\bcnnc\b|кита[йея]|中国"),
    "Индия": ("asia", r"\bindia(?:n)?\b|\bинди[яиюей]\b"),
    "Бангладеш": ("asia", r"bangladesh|бангладеш"),
    "Пакистан": ("asia", r"pakistan|пакистан"),
    "Турция": ("asia", r"\bturkey\b|türkiye|турци[ияю]"),
    "Южная Корея": ("asia", r"korea|коре[ияй]"),
    "Япония": ("asia", r"\bjapan(?:ese)?\b|япони[ияю]"),
    "ОАЭ": ("asia", r"\bUAE\b|\bОАЭ\b|united arab emirates"),
    "Индонезия": ("asia", r"indonesia|индонези"),
    "Вьетнам": ("asia", r"vietnam|вьетнам"),
    "Египет": ("africa", r"egypt|егип"),
    "ЮАР": ("africa", r"south africa|\bюар\b"),
    "Гана": ("africa", r"\bghana\b|\bган[аыеу]\b"),
    "Кения": ("africa", r"kenya|кени[ияю]"),
    "Великобритания": ("europe", r"\bUK\b|britain|british|великобритан"),
    "Франция": ("europe", r"\bfrance\b|french|франци[ияю]"),
    "Венгрия": ("europe", r"hungar|венгр"),
    "Чехия": ("europe", r"\bczech(?:ia)?\b|чехи"),
    "Словакия": ("europe", r"slovak|словаки"),
    "Польша": ("europe", r"\bpoland\b|польш"),
    "Украина": ("europe", r"ukrain|украин"),
    "Швеция": ("europe", r"sweden|swedish|швец"),
    "Швейцария": ("europe", r"swiss|switzerland|швейцар"),
    "Финляндия": ("europe", r"finland|finnish|финлянд"),
    "Германия": ("europe", r"german(?:y)?\b|германи"),
    "США": ("americas", r"\b(?:US|USA|США)\b|united states"),
    "Канада": ("americas", r"canada|canadian|канад"),
    "Аргентина": ("americas", r"argentin|аргентин"),
    "Бразилия": ("americas", r"brazil|бразил"),
    "Австралия": ("oceania", r"australia|австрали"),
}
COUNTRY_PATTERNS = {name: (region, pattern(regex)) for name, (region, regex) in COUNTRIES.items()}

# Match sites before country names: an export project belongs to the host country.
PROJECTS = (
    ("Ленинградская АЭС-2", "Россия", "ВВЭР-1200", r"л[аэ]а?эс[- ]?2\b|ленинградск\w*\s+(?:аэс|атомн\w* станци\w*)(?:[- ]?2)?|leningrad(?:skaya)?\s+npp(?:[- ]?2)?"),
    ("Курская АЭС-2", "Россия", "ВВЭР-ТОИ", r"курск\w*\s+аэс[- ]?2\b|kursk(?:aya)?\s+(?:npp[- ]?)?2\b"),
    ("Курская АЭС", "Россия", "", r"курск\w*\s+аэс\b|kursk\s+npp\b"),
    ("Кольская АЭС-2", "Россия", "", r"кол?ь?ск\w*\s+аэс[- ]?2\b|каэс[- ]?2\b|kola\s+npp[- ]?2\b"),
    ("Кольская АЭС", "Россия", "", r"кольск\w*\s+аэс\b|kola\s+npp\b"),
    ("Смоленская АЭС-2", "Россия", "", r"смоленск\w*\s+аэс[- ]?2\b|саэс[- ]?2\b|smolensk\s+npp[- ]?2\b"),
    ("ОДЭК «Прорыв»", "Россия", "БРЕСТ-ОД-300", r"брест[- ]од[- ]300|brest[- ]od[- ]300|одэк"),
    ("Белорусская АЭС", "Беларусь", "ВВЭР-1200", r"белаэс|белорусск\w*\s+аэс|островецк\w*\s+аэс|belarusian\s+(?:npp|nuclear)|ostrovets"),
    ("Балхаш", "Казахстан", "", r"балхаш|balkhash"),
    ("Аккую", "Турция", "ВВЭР-1200", r"аккую|akkuyu|阿库尤"),
    ("Пакш-2", "Венгрия", "ВВЭР-1200", r"пакш\s*[-–]?\s*(?:2|ii)|paks\s*[-–]?\s*(?:2|ii)\b"),
    ("Эль-Дабаа", "Египет", "ВВЭР-1200", r"(?:эль[- ]?)?дабаа|(?:el[- ]?)?dabaa"),
    ("Руппур", "Бангладеш", "ВВЭР-1200", r"руппур|rooppur|ruppur"),
    ("Куданкулам", "Индия", "", r"куданкулам|kudankulam"),
    ("Хинкли-Пойнт C", "Великобритания", "EPR", r"хинкли[- ]пойнт|hinkley point"),
    ("Сайзвелл C", "Великобритания", "EPR", r"сайзвелл|sizewell c"),
    ("Дарлингтон", "Канада", "", r"дарлингтон|darlington"),
    ("Тяньвань", "Китай", "", r"тяньван\w*|tianwan|田湾"),
    ("Саньмэнь", "Китай", "AP1000 / CAP1000", r"саньм[эе]н\w*|sanmen|三门"),
    ("Саньао", "Китай", "Hualong One", r"сан[ьъ]?ао|san['’]?ao|三澳"),
    ("Тайшань", "Китай", "", r"тайшан\w*|taishan|台山"),
    ("Хайян", "Китай", "", r"хайян\w*|haiyang|海阳"),
    ("Байлун", "Китай", "", r"байлун\w*|bailong|白龙"),
    ("Лайян", "Китай", "", r"лайян\w*|laiyang|莱阳"),
    ("Шидаован", "Китай", "", r"шидаован\w*|shidaowan|shidao bay|石岛湾"),
    ("Чанцзян", "Китай", "", r"чанцзян\w*|changjiang|昌江"),
    ("Сяпу", "Китай", "", r"сяпу|xiapu|霞浦"),
    ("Сюйвэй", "Китай", "", r"сюйв[эе]й|xuwei|徐圩"),
    ("Чжанчжоу", "Китай", "Hualong One", r"чжанчжоу|zhangzhou|漳州"),
    ("Тайпинлин", "Китай", "Hualong One", r"тайпинлин\w*|taipingling|太平岭"),
    ("Сюйдапу", "Китай", "", r"сюйда(?:пу|бао)|xuda(?:pu|bao)|徐大堡"),
    ("Цзиньцимэнь", "Китай", "Hualong One", r"цзиньцимэнь|jinqimen|金七门"),
    ("Чжаоюань", "Китай", "", r"чжаоюань|zhaoyuan|招远核电"),
    ("Луфэн", "Китай", "", r"луфэн\w*|lufeng|陆丰"),
    ("Карачи", "Пакистан", "", r"карачи|karachi|卡拉奇"),
    ("Чашма", "Пакистан", "", r"чашм\w*|chashma|恰希玛"),
)
PROJECT_PATTERNS = [(name, country, model, pattern(regex)) for name, country, model, regex in PROJECTS]

COMPANIES = {
    "titan": ("ТИТАН-2", r"титан\s*[-–]?\s*2|titan\s*[-–]?\s*2"),
    "rossem": ("Трест РосСЭМ", r"росс[эе]м|росспецэнергомонтаж|\brossem\b"),
    "nikimt": ("НИКИМТ-Атомстрой", r"ники[мн]т|nikimt"),
    "ase": ("Атомстройэкспорт", r"атомстройэкспорт|atomstroyexport"),
    "aep": ("Атомэнергопроект", r"атомэнергопроект|atomenergoproekt"),
    "esm": ("Энергоспецмонтаж", r"энергоспецмонтаж|energospecmontazh|energospecialmontazh"),
    "sus": ("СУС", r"строительн\w+ управлен\w+ северо[- ]запада|\b(?:ао|зао)\s*[«“\"']?сус\b"),
    "cnnc": ("CNNC", r"\bcnnc\b|china national nuclear corporation|中核集团|中国核工业集团"),
    "cgn": ("CGN", r"\bcgnp?\b|china general nuclear|中广核"),
    "spic": ("SPIC", r"\bspic\b|state power investment corporation|国家电投|\b(?:haiyang|bailong|laiyang)\b|хайян|байлун|лайян|海阳|白龙|莱阳"),
    "huaneng": ("China Huaneng", r"huaneng|хуанэн|中国华能|\bshidaowan\b|шидаован|石岛湾"),
    "cnec": ("CNEC", r"\bcnec\b|china nuclear engineering\s*(?:and|&)\s*construction|中国核建"),
    "cni22": ("CNI22", r"\bcni[ -]?22\b|中核二二"),
    "cni23": ("CNI23", r"\bcni[ -]?23\b|中核二三"),
    "cni24": ("CNI24", r"\bcni[ -]?24\b|中核二四"),
    "cni5": ("CNI5", r"\bcni[ -]?5\b|中核五公司|中核五建"),
    "cnhx": ("CNHX / Huaxing", r"\bcnhx\b|huaxing|中核华兴"),
    "ceec": ("Energy China", r"\bceec\b|energy china|china energy engineering|中国能建"),
    "powerchina-ne": ("POWERCHINA Nuclear", r"powerchina nuclear|电建核电"),
    "powerchina": ("POWERCHINA", r"\bpowerchina\b|power construction corporation of china|中国电建"),
}
COMPANY_PATTERNS = {id_: (name, pattern(regex)) for id_, (name, regex) in COMPANIES.items()}

STAGES = {
    "first_concrete": ("Первый бетон", r"перв\w*\s+(?:атомн\w*\s+)?бетон|first (?:structural |nuclear |safety )?concrete|\bFCD\b|第一罐混凝土|首罐混凝土"),
    "commissioning": ("Испытания и пусконаладка", r"гидроиспытан|пусконалад|опрессовк|промывк\w+ контур|холодн\w+ испытан|горяч\w+ обкатк|cold (?:functional )?test|hot (?:functional )?test|hydrostatic test|冷试|热试"),
    "fuel_loading": ("Загрузка топлива", r"загруз\w+ (?:ядерн\w+ )?топлив|fuel load(?:ing|ed)|装料|燃料装载"),
    "criticality": ("Первая критичность", r"перв\w+ критичност|физ(?:ическ\w+ )?пуск|first criticality|首次临界|首次达到临界"),
    "grid": ("Подключение к сети", r"подключ\w*.{0,24}\bк сети|выдал\w* (?:перв\w+ )?электроэнерг|(?:connected?|synchroni[sz]\w+) (?:to|with) (?:the )?grid|grid connect(?:ion|ed)|并网"),
    "operation": ("Промышленная эксплуатация", r"(?:ввод\w*|введ\w+) в (?:промышленн\w+ |коммерческ\w+ )?эксплуатаци|commercial operation|投入商业运行|商运"),
    "licensing": ("Разрешение на сооружение", r"разрешени\w+ на строительств|лицензи\w+ на сооружени|construction (?:permit|licen[cs]e)|建造许可证"),
    "construction": ("Строительно-монтажные работы", r"бетонир|фундаментн\w+ плит|гермооболоч|установ\w+.{0,30}(?:реактор|парогенератор|ловушк|кран|купол)|монтаж|сварк\w+.{0,20}(?:гцк|контур)|nuclear island|conventional island|steel liner|dome hoist|steel dome|main works commenc|concret(?:e work|ing)|construction (?:begin|start|progress|milestone)|(?:completed|manufactured).{0,30}reactor components|reactor components (?:completed|manufactured)|主体工程开工|穹顶吊装|钢衬里|核岛|常规岛|浇筑"),
}
STAGE_PATTERNS = {key: (name, pattern(regex)) for key, (name, regex) in STAGES.items()}

TOPIC_PATTERNS = {
    "digital": r"цифров\w+ двойник|искусственн\w+ интеллект|аддитивн\w+ технолог|\bgenai\b|\bai platform|artificial intelligence|digital twin|人工智能|数字孪生",
    "back_end": r"радиоактивн\w+ отход|отработавш\w+ (?:ядерн\w+ )?топлив|вывод\w* из эксплуатации|\bтро\b|пункта? захоронения|radioactive waste|spent (?:nuclear )?fuel|decommission|深地质处置|放射性废物|乏燃料",
    "advanced": r"\b(?:смр|мсмр|ммар|ммр|smr|amr|htgr)\b|мал\w+ модульн\w+ реактор|мал\w+ мощност|small modular|advanced reactors?|molten salt reactor|fast breeder|натри\w+ теплоносител|高温气冷堆|小型模块化|快堆",
    "fuel": r"\bтоплив\w*|обогащени|уран|твэл|твс\b|fuel (?!economy)|uranium|enrichment|fuel cycle|燃料|铀",
    "safety": r"безопасност|регулятор|надзор|госэкспертиз|ядерн\w+ гаранти|лицензи|\bsafety\b|\bregulat\w+|\blicen[cs]\w+|\bnrc\b|核安全|许可证",
    "economy": r"рынок|финансирован|инвестици|стоимост|сделк\w*|тариф|контракт|экономик|finance|investment|market|contracts?|costs?|funding|投资|合同",
    "reactors": r"реактор|эксплуатац\w+|энергоблок|выработк\w+|\b(?:pwr|bwr|epr|rbmk)\b|reactor|nuclear power unit|power generation|unit\s+\d+|反应堆|机组",
    "technology": r"радиофарм|ядерн\w+ медицин|изотоп|исследован|технологи|nuclear medicine|isotope|radiopharm|research|nuclear technology|核医学|同位素|核技术",
}
TOPIC_PATTERNS = {key: pattern(regex) for key, regex in TOPIC_PATTERNS.items()}
INDUSTRY = pattern(r"\bаэс\b|\bnpp\b|атомн\w+|ядерн\w+|радиоактив|реактор|\bnuclear\b|\bradiopharm|\buranium\b|核电|核能|核岛|反应堆|核工业")
OTHER_POWER = pattern(r"tidal flat pv|photovoltaic|solar farm|wind farm|фотоэлектр|ветропарк|光伏|海上风电|抽水蓄能")
STRONG = tuple(map(pattern, (
    r"бетонир|арматур|опалуб|фундаментн\w+ плит|зали\w+ бетона|concret|浇筑|第一罐混凝土",
    r"монтаж|стыковк|такелаж|отгрузк|поставк\w+ оборуд|установ\w+.{0,35}(?:насос|реактор|парогенератор|кран|купол|модул)|hoist|install|deliver|吊装|安装|交付",
    r"сварк|сварн\w+ шов|неразрушающ\w+ контрол|дефектоскоп|\bгцк\b|weld|non.destructive|焊接",
    r"ловушк\w+ расплав|устройств\w+ локализаци\w+ расплав|корпус\w* реактор|парогенератор|полярн\w+ кран|турбинн\w+ остров|reactor vessel|steam generator|core catcher|nuclear island|conventional island|核岛|常规岛|主泵",
    r"гермооболоч|купол|градирн|контайнмент|containment|steel liner|cooling tower|穹顶|钢衬里",
    r"испытан|тестиру|пусконалад|компактизац|гидроиспытан|опрессов|commissioning|test(?:ing|ed)|冷试|热试",
    r"разрешени\w+ на строительств|госэкспертиз|проектн\w+ документаци|construction licen[cs]e|建造许可证",
)))
WEAK = tuple(map(pattern, (r"строительств|стройк|строящ|construction|工程", r"энергоблок|площадк|power unit|机组", r"\bпроект\w*|\bэтап\w*|\bproject\w*|项目")))
EXCLUSIONS = tuple(map(pattern, (
    r"ваканси|трудоустро|собеседован|набор (?:персонала|сотрудников)|стажировк|\bcareer[s]?\b|\bhiring\b|recruitment|招聘|校园招聘|人才",
    r"студент|школьник|выпускник|профориентац|экскурси|\bstudent\w*|internship|students? visit|校园",
    r"награжд|получи\w+ наград|юбиле|поздрав|конкурс\w*\s+(?!на |по отбору)|чемпионат|соревнован|\bawards\b|award ceremony|anniversary|congratulat|skills competition|表彰|劳模|先进工作者|榜样|一线风采",
    r"субботник|волонт[её]р|благотвор|спартакиад|ветеран|футбол|зарыблен|мальков|добрые города|вахта памяти|charit|volunteer|poverty alleviation|捐赠|志愿服务",
    r"党委|党建|主题教育|民主生活会|\bparty committee\b|党支部",
)))
PROTOCOL = pattern(r"форум|конференци|семинар|рабоч\w+\s+встреч|пров[её]л\w*\s+встреч|договорил\w+ о сотрудничеств|\b(?:forum|roundtable|courtesy visit|met with|study tour)\b|座谈|会见|拜访|调研|签署战略合作协议")
PROMOTION = pattern(r"подписывайтесь|розыгрыш|оставляйте бусты|#(?:дайджест|видео|цифра|карьера|спорт|hr)\b|работа кипит|выходим на новый уровень|на высоком уровне|核电长征路|砥砺奋进")
PLANNED = pattern(r"планиру|намечен|ожидает|предстоит|готов\w* к|подготов\w+ к|может состояться|\bwill\b|\bplans? to\b|\bexpect\w*\b|\bscheduled\b|\btarget\w*\b|ready for|prepar\w+ for|paves? the way|预计|计划|拟于")

NUMBER = r"\d+(?:(?:[.,]\d+)|(?:[ \u00a0\u202f]\d{3}))*"
AMOUNT = r"(?:тыс\.?|млн\.?|млрд\.?|трлн\.?|миллион\w*|миллиард\w*|триллион\w*|thousand|million|billion|trillion|[万亿])"
MONEY = pattern(rf"(?:(?:(?:US|C|A)?\$|[€£¥])\s*{NUMBER}(?:[\s-]*{AMOUNT})?|{NUMBER}\s*(?:{AMOUNT}\s*)?(?:руб(?:л(?:ей|я|ь))?\.?|₽|доллар\w*|евро|юан\w*|(?:US|C|A)\$|USD|EUR|CNY|RUB|GBP|dollars?|euros?|yuan|元))")
MEASURES = pattern(rf"{NUMBER}\s*(?:м\s?[³²32]|m[³²32]|кубометр\w*|cubic metres?|million kwh|кВт(?:[·-]?ч)?|МВт(?:[·-]?ч)?|ГВт(?:[·-]?ч)?|kWh|MWh|GWh|GWe|MWe|GW|MW|kW|тонн\w*|tonnes?|тыс\.?\s*т|т\b|МПа|MPa|bar\b|°\s*[cс]|%|米|兆瓦|吨|立方米|亿千瓦时)(?![a-zа-я\d])")
MODEL = pattern(r"\b(?:ввэр[- ]?(?:тои|\d{3,4})|vver[- ]?(?:toi|\d{3,4})|бн[- ]?\d{3,4}|(?:рбмк|rbmk)(?:[- ]?\d{3,4})?|бpест[- ]?од[- ]?300|брест[- ]?од[- ]?300|brest[- ]?od[- ]?300|bwrx[- ]?300|ap\s?1000|cap\s?1[04]00|acp\s?100|apr[- ]?1400|hpr\s?1000|epr2?|candu(?:[- ]?6)?|htgr|htr[- ]?pm(?:600)?|hualong\s*(?:one|1))\b|华龙一号")
MONTHS = r"январ\w*|феврал\w*|март\w*|апрел\w*|ма[йяе]|июн\w*|июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*|january|february|march|april|may|june|july|august|september|october|november|december"
DEADLINE = pattern(rf"\b(?:[1-4]|iv|iii|ii|i)\s*(?:-й\s*)?квартал\w*\s+(?:20\d\d)|\bQ[1-4]\s*20\d\d|20\d\d\s*年\s*\d{{1,2}}\s*月(?:\s*\d{{1,2}}\s*日)?|\b(?:{MONTHS})\s+20\d\d|\b(?:до|к|в|by|in|until)\s+(?:(?:конц\w+|середин\w+|начал\w+|end of|mid|early|late)\s+)?20\d\d\b")
ORDINALS = {
    "перв": 1, "втор": 2, "трет": 3, "четв": 4, "пят": 5, "шест": 6, "седь": 7, "вось": 8, "девя": 9,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
}
ORDINAL = "|".join(fr"{word}\w*" if not word.isascii() else word for word in ORDINALS)
UNIT = pattern(rf"(?<![а-яa-z])(?:энергоблок\w*|блок\w*|(?:power )?units?)\s*(?:№|no\.?|#)?\s*(\d{{1,2}})(?!\d|\s*[,и]\s*\d|\s+and\s+\d|\s*(?:или|or)\s*\d)|\b({ORDINAL})\s+(?:[a-z’'-]+\s+)?(?:энергоблок\w*|блок\w*|unit)\b|(\d{{1,2}}|[一二三四五六七八九十])\s*号\s*(?:机组|反应堆)?")
PLANT_LINK = pattern(r"https?://(?:www\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)/[^\s]+")


def find_unit(text, project_match=None):
    for matches in UNIT.finditer(text):
        digits, ordinal, chinese = matches.groups()
        if digits or (chinese and chinese.isdigit()):
            return digits or chinese
        if chinese:
            return str("一二三四五六七八九十".index(chinese) + 1)
        if ordinal:
            ordinal = ordinal.casefold()
            number = ORDINALS.get(ordinal) or ORDINALS.get(ordinal[:4]) or ORDINALS.get(ordinal[:3])
            if number:
                return str(number)
    if project_match:
        suffix = text[project_match.end():]
        number = re.match(r"[ -]+(\d{1,2})(?!\d)(?=['’\s,.!?]|$)", suffix)
        if number:
            return number[1]
    return ""


def matches(regex, text):
    return list(dict.fromkeys(match.group() for match in regex.finditer(text)))[:6]


def normalized_model(model):
    key = re.sub(r"[ -]", "", model.casefold())
    if key in {"hualongone", "hualong1", "华龙一号", "hpr1000"}:
        return "Hualong One"
    if key.startswith(("vver", "ввэр")):
        number = key[4:].upper()
        return "ВВЭР-" + ("ТОИ" if number == "TOI" else number)
    if key.startswith(("brest", "брест")):
        return "БРЕСТ-ОД-300"
    return model.upper() if model.isascii() else model


def analyze(article, source):
    title = unicodedata.normalize("NFKC", article["title"])
    if OTHER_POWER.search(title) and not INDUSTRY.search(title):
        return None
    summary = unicodedata.normalize("NFKC", article.get("summary", ""))
    text = f"{title} {summary}"
    category = article.get("source_category", "")
    headline_projects = [(item, match) for item in PROJECT_PATTERNS if (match := item[3].search(title))]
    project = headline_projects[0][0] if headline_projects else None
    if not project:
        project = next((item for item in PROJECT_PATTERNS if item[3].search(summary)), None)
    project_name, country, default_model = project[:3] if project else ("", "", "")
    countries = [name for name, (_, regex) in COUNTRY_PATTERNS.items() if regex.search(title)]
    if not countries:
        countries = [name for name, (_, regex) in COUNTRY_PATTERNS.items() if regex.search(summary)]
    if country:
        countries = [country]
    regions = list(dict.fromkeys(COUNTRY_PATTERNS[name][0] for name in countries))
    company_ids = [id_ for id_, (_, regex) in COMPANY_PATTERNS.items() if regex.search(text) or source.get("company") == id_]
    unit = find_unit(title, project[3].search(title) if project else None)
    summary_projects = [(item, match) for item in PROJECT_PATTERNS if (match := item[3].search(summary))]
    if not unit and project and len(summary_projects) == 1:
        unit = find_unit(summary, project[3].search(summary))

    tech = matches(MEASURES, text)
    models = matches(MODEL, text)
    model = normalized_model(models[0]) if models else default_model
    costs = matches(MONEY, text)
    dates = matches(DEADLINE, text)

    # Prefer the last confirmed milestone in a headline. A scheduled milestone
    # can inform the export but should not advance a reactor in the tracker.
    stage = ""
    stage_order = ("operation", "grid", "criticality", "fuel_loading", "commissioning", "first_concrete", "licensing", "construction")
    for key in stage_order:
        if STAGE_PATTERNS[key][1].search(title):
            stage = key
            break
    if stage == "construction" and "主体工程开工" in title and STAGE_PATTERNS["first_concrete"][1].search(summary):
        stage = "first_concrete"
    if not stage and headline_projects and unit:
        lead = re.split(r"(?<=[.!?。！？])\s+", summary, maxsplit=1)[0]
        if not PLANNED.search(lead):
            stage = next((key for key in stage_order if STAGE_PATTERNS[key][1].search(lead)), "")
    confirmed_stage = stage if not PLANNED.search(title) else ""
    strong = sum(bool(marker.search(text)) for marker in STRONG)
    weak = sum(bool(marker.search(text)) for marker in WEAK)
    excluded = sum(bool(marker.search(title)) for marker in EXCLUSIONS)
    exclusion_in_summary = sum(bool(marker.search(summary)) for marker in EXCLUSIONS)
    specificity = bool(project or unit or model or tech or costs or dates or stage)
    score = 2 * strong + weak + 2 * specificity + 2 * bool(confirmed_stage) - 3 * excluded
    score -= 2 * bool(PROMOTION.search(title)) + 2 * bool(PROTOCOL.search(title) and not confirmed_stage)
    score -= 2 * bool(exclusion_in_summary and not specificity) + bool(source.get("company") and not project)
    if source["id"] == "titan-projects":
        score += 2
    if "titan" in company_ids and project and project[3].search(title):
        score += 2
    if "nikimt" in company_ids and (STRONG[2].search(text) or "компактизац" in text.casefold()):
        score += 3
    if "rossem" in company_ids and source["id"] in {"atomic-energy", "energyland"} and "строительств" in category.casefold():
        score += 1
    if re.search(r"^\W*[\U0001F300-\U0001FAFF⚡✅]", title) and not re.search(r"\d", title):
        score -= 1
    industry = bool(project or INDUSTRY.search(title) or INDUSTRY.search(category) or INDUSTRY.search(summary)
                    or (source.get("company") and stage and STAGE_PATTERNS[stage][1].search(title)
                        and model))
    if not industry or excluded:
        return None

    build = bool(stage or (strong and WEAK[0].search(text)))
    if PROTOCOL.search(title) and not confirmed_stage and not (build and strong and (tech or costs)):
        return None
    if build and (not specificity or score < 2):
        return None
    if PROMOTION.search(title) and not (build and specificity and score >= 4):
        return None

    topic = next((key for key, regex in TOPIC_PATTERNS.items() if regex.search(title)), "")
    if stage and (stage != "operation" or source.get("company") or not topic) and topic not in {"advanced", "back_end", "digital"}:
        topic = "construction" if stage != "licensing" else "safety"
    if not topic:
        topic = "construction" if build else next(
            (key for key, regex in TOPIC_PATTERNS.items() if regex.search(f"{category} {summary}")), "technology"
        )
    headline_sites = {match.start() for _, match in headline_projects}
    unambiguous = len(headline_sites) == 1 or (not headline_sites and len(summary_projects) == 1)
    tracker_stage = confirmed_stage if unambiguous and project and unit and score >= 4 else ""
    links = article.get("publisher_links", []) or PLANT_LINK.findall(summary)
    return {
        **article, "topic": topic, "regions": regions, "countries": countries, "project": project_name,
        "unit": unit, "reactor": model, "stage": stage, "tracker_stage": tracker_stage,
        "companies": company_ids, "score": score, "priority": "low" if build and score < 4 else "normal",
        "technical": tech, "costs": costs, "deadlines": dates,
        "primary": bool(source.get("primary") and not re.match(r"https?://t\.me/", article["url"])),
        "cites_publisher": bool(links),
    }


def title_words(title):
    return set(re.findall(r"[a-zа-яё]{3,}|\d+|[\u3400-\u9fff]{2}", title.casefold()))


EQUIPMENT = tuple(map(pattern, (
    r"ловушк\w+ расплав|устройств\w+ локализаци\w+ расплав|core catcher|堆芯捕集器",
    r"корпус\w* реактор|reactor (?:pressure )?vessel|反应堆压力容器",
    r"парогенератор|steam generator|蒸汽发生器",
    r"полярн\w+ кран|polar crane|环吊",
    r"купол|steel dome|穹顶",
)))
CONSTRUCTION_ACTIONS = tuple(map(pattern, (
    r"монтаж|смонтир|установ|install|hoist|吊装|安装",
    r"достав|отгруз|постав|deliver|ship|交付|运抵",
    r"изготов|изготовлен|manufactur|fabricat|完工",
)))


def construction_signature(article):
    if article["tracker_stage"] != "construction":
        return None
    title = article["title"]
    equipment = next((index for index, regex in enumerate(EQUIPMENT) if regex.search(title)), None)
    action = next((index for index, regex in enumerate(CONSTRUCTION_ACTIONS) if regex.search(title)), None)
    if equipment is not None and action is not None:
        return article["project"], article["unit"], equipment, action
    return None


def published_time(article):
    return datetime.fromisoformat(article["published_at"].replace("Z", "+00:00"))


def deduplicate(articles, source_rank, canonical_url):
    """Keep the original where exact titles or independently dated milestones match."""
    ranked = sorted(articles, key=lambda a: (
        not a["primary"], not a["cites_publisher"], source_rank[a["source_id"]], -a["score"], a["published_at"]
    ))
    kept = []
    seen_urls = set()
    seen_titles = set()
    for article in ranked:
        url = canonical_url(article["url"])
        key = re.sub(r"[^\w]+", "", article["title"].casefold())
        if url in seen_urls or key in seen_titles:
            continue
        words = title_words(article["title"])
        published = published_time(article)
        signature = construction_signature(article)
        duplicate = False
        for other, other_words, other_date, other_signature in kept:
            gap = abs((published - other_date).total_seconds())
            if gap > 5 * 86400:
                continue
            if article["project"] and other["project"] and article["project"] != other["project"]:
                continue
            if article["unit"] and other["unit"] and article["unit"] != other["unit"]:
                continue
            same_milestone = (article["tracker_stage"] in {"first_concrete", "criticality", "grid", "fuel_loading", "operation"}
                              and article["tracker_stage"] == other["tracker_stage"]
                              and article["project"] == other["project"] and article["unit"] == other["unit"])
            denominator = math.sqrt(len(words) * len(other_words))
            similar_title = (denominator and len(words & other_words) >= 5
                             and len(words & other_words) / denominator >= 0.86)
            same_installation = signature is not None and signature == other_signature and gap <= 36 * 3600
            if same_milestone or similar_title or same_installation:
                other["companies"] = list(dict.fromkeys(other["companies"] + article["companies"]))
                duplicate = True
                break
        if not duplicate:
            kept.append((article, words, published, signature))
            seen_urls.add(url)
            seen_titles.add(key)
    return sorted((entry[0] for entry in kept), key=lambda a: (a["priority"] == "low", -published_time(a).timestamp()))


def build_tracker(articles, previous=()):
    units = {(row["project"], row["unit"]): row for row in previous if row.get("events")}
    for article in sorted(articles, key=lambda item: item["published_at"], reverse=True):
        if not article["tracker_stage"]:
            continue
        project = article["project"]
        unit = article["unit"]
        key = (project, unit)
        if key not in units:
            units[key] = {
                "project": project, "unit": unit, "country": article["countries"][0], "reactor": "",
                "events": [],
            }
        row = units[key]
        if article["reactor"] and (not row["reactor"] or article["published_at"] >= row["events"][0]["published_at"]):
            row["reactor"] = article["reactor"]
        event = {
            "stage": article["tracker_stage"], "published_at": article["published_at"],
            "title": article["title"], "url": article["url"], "source": article["source"],
        }
        row["events"] = sorted([event] + [item for item in row["events"] if item["url"] != event["url"]],
                               key=lambda item: item["published_at"], reverse=True)[:12]
    return sorted(units.values(), key=lambda row: row["events"][0]["published_at"], reverse=True)
