"""Contextual multilingual scope screening. Terms alone never establish a live opportunity."""
from __future__ import annotations
import re, unicodedata
from lxml import html,etree

def plain(value):
    if not value:return ''
    try:
        root=html.fromstring(str(value))
        for node in root.xpath('//script|//style'):node.drop_tree()
        value=root.text_content()
    except (ValueError,TypeError,etree.ParserError):pass
    return ' '.join(str(value).split())

def norm(value):
    value=plain(value).casefold().replace('ı','i')
    # Thai prefixes are often attached directly to English product names. Both are Unicode
    # word characters, so a regex \b alone cannot find the start of the English name.
    value=re.sub(r'(?<=[\u0e00-\u0e7f])(?=[a-z0-9])|(?<=[a-z0-9])(?=[\u0e00-\u0e7f])',' ',value)
    return ''.join(c for c in unicodedata.normalize('NFKD',value) if not unicodedata.combining(c) or '\u0e00'<=c<='\u0e7f')

LINE=re.compile(r'\b(?:overhead|aerial)\s+(?:(?:power|electric(?:al)?|transmission|distribution)\s+)*(?:line|conductors?|cables?|network)|\b(?:power|electric(?:al|ity)?|transmission|distribution)\s+(?:(?:transmission|distribution)\s+)?lines?\b|\breconduct(?:or|oring)|\b(?:linhas?|lineas?)\s+(?:(?:aereas?|electricas?|primarias?|secundarias?)\s*)?(?:de\s+)?(?:transmissao|transmision|distribuicao|distribucion|(?:alta|media|baixa|baja)\s+tens[aio]o?n)|\bredes?\s+(?:aereas?|primarias?|secundarias?|de\s+distribui(?:cao|cion))|\b(?:enerji\s+(?:iletim|nakil)\s+hatt|havai\s+(?:hat|enerji)|eih\b|sutt\b|sutet\b|jaringan\s+(?:transmisi|distribusi)|saluran\s+udara)|สายส่ง|สายจำหน่าย',re.I)
INSULATOR=re.compile(r'\b(?:insulators?|isoladores?|aisladores?|izolator\w*)\b|ลูกถ้วย')
ELECTRIC=re.compile(r'\b(?:electri\w*|eletric\w*|enerji|kv|kilovolt|substation\w*|subestac\w*|transmission|poste\w*|conductors?|condutor(?:es)?|glass|vidrio|vidro|suspension|suspensao|porcelana|porselen|cap.and.pin)\b|ไฟฟ้า')
FITTING=re.compile(r'\b(?:line hardware|line fittings|ferragens?|herrajes|crossarms?|cruzetas?|armatures?|steel.core|acsr|aaac|guy wire|parallel groove clamp|compression connector)\b|สายอลูมิเนียมแกนเหล็ก|สายอลูมิเนียม|สายอะลูมิเนียม')
WEAK=re.compile(r'\b(?:electrification|eletrificacao|electrificacion|substation\w*|subestac\w*|transmission and distribution|(?:electric(?:al|ity)?|eletric[ao]?)\s+(?:network|transmission)|rede\s+eletrica|(?:transmision|transporte)\s+electric[ao])\b|\bgardu\b')
NON_GRID=re.compile(r'\b(?:overhead\s+(?:scanner|projector|cost|expense)|scanners?\s+(?:planetarios?|overhead)|canoa\s+havaiana|porta\s+de\s+vidro|door\s+hardware|playground|banheiros?\s+quimicos?|palco|gaming\s+grid|dental|odontolog\w*|impressoras?|printers?|photocopiers?)\b')
BUILDING=re.compile(r'\b(?:lavanderia|hospital|escola|edificios?|building|pisos?|internal wiring|instalacoes\s+internas)\b')
OVERHEAD=re.compile(r'\b(?:overhead|aerial|aere[ao]s?|havai|saluran\s+udara|sutt|sutet)\b|สายส่งอากาศ|สายป้อนอากาศ|สายจำหน่ายอากาศ')
TRANSMISSION_LINE = re.compile(
    r'\b(?:transmission(?:\s+power)?\s+(?:lines?|towers?)|'
    r'power\s+transmission\s+(?:lines?|towers?)|'
    r'(?:linhas?|lineas?)\s+(?:aereas?\s+)?(?:de\s+)?(?:transmissao|transmision|alta tensao|alta tension)|'
    r'jaringan\s+transmisi|(?:sutt|sutet|ohl)|enerji\s+(?:iletim|nakil)\s+hatt\w*)\b|'
    r'สายส่ง(?:ไฟฟ้า)?|ระบบส่งไฟฟ้า'
)
LINE_WORK = re.compile(
    r'\b(?:construct\w*|construc\w*|reconstruct\w*|reconstruc\w*|rebuild\w*|'
    r'(?:reconduct|recondut|reconduc|rekondukt)\w*|rehabilitat\w*|reabilit\w*|'
    r'renov\w*|upgrad\w*|uprat\w*|extens\w*|expan\w*|ampliac\w*|moderni[sz]\w*|'
    r'replace\w*|reforc\w*|repotencia\w*|remanej\w*|refor[mz]\w*|instal\w*|ade[qc]uac\w*|'
    r'pembangunan|penggantian|pemasangan|yapim\w*|tesisi|yenileme)\b|'
    r'ก่อสร้าง|ปรับปรุง|ขยาย|ติดตั้ง|ทดแทน|พาดสาย|เพิ่มขีดความสามารถ'
)
BIRD_PROTECTION = re.compile(
    r'\b(?:bird[ -]+(?:flight[ -]+)?(?:diverters?|guards?|deterrents?|protection)|'
    r'(?:dispositivos?\s+)?anti[ -]?aves|salvapajaros|proteccion\s+(?:contra|para)\s+aves|'
    r'sinalizadores?\s+(?:de|para)\s+aves|protecao\s+contra\s+aves|'
    r'kus\s+(?:kovucu|koruyucu)|pelindung\s+burung)\b|อุปกรณ์ป้องกันนก|อุปกรณ์ไล่นก'
)
GRID_SCALE = re.compile(r'\b\d+(?:[.,]\d+)?[\s-]*(?:kv|kilovolts?)\b|กิโลโวลต์|เควี')
SUBSTATION_ASSET = re.compile(
    r'\b(?:substations?|switchyards?|subesta\w*|trafo\s+merkez\w*|gardu\s+induk)\b|สถานีไฟฟ้า')
AIR_INSULATION = re.compile(
    r'\b(?:ais|air[\s\u2010-\u2015-]+insulat\w*|hava\s+(?:yalitimli|izolasyonlu)|'
    r'aislad\w*\s+(?:en|por)\s+aire|isolad\w*\s+a\s+ar|berisolasi\s+udara)\b|ฉนวนอากาศ')
GAS_INSULATION = re.compile(r'\b(?:gis|gas[ -]+insulat\w*|aislad\w*\s+en\s+gas|sf6)\b')
SUBSTATION_WORK = re.compile(
    r'\b(?:turn[ -]?key|anahtar\s+teslim\w*|construct\w*|reconstruct\w*|erection|commissioning|'
    r'expan\w*|upgrad\w*|moderni[sz]\w*|rehabilita\w*|construc\w*|construcao|ampliac\w*|montagem|'
    r'yapim\w*|pembangunan)\b|ก่อสร้าง|ขยาย')
STANDALONE_SUBSTATION_PURCHASE = re.compile(
    r'\b(?:transformer(?:es|s)?|transformador\w*|circuit\s+breakers?|switchgear|'
    r'shunt\s+reactors?|switchboard\w*|consultancy|consultant\w*|consultoria|'
    r'(?:routine|preventive)\s+maintenance|traction|railway|railroad)\b')
TRANSMISSION_VOLTAGE = re.compile(
    r'\b(\d+(?:[.,]\d+)?(?:\s*/\s*\d+(?:[.,]\d+)?)*)\s*-?\s*(?:(?:kv|kilovolts?)\b|เควี|กิโลโวลต์)')
VOLTAGE_LINE = re.compile(r'\b(?:lines?|lineas?|linhas?|feeders?|alimentador\w*|hat\w*)\b|สายส่ง|สายป้อน|สายจำหน่าย')
REGIONAL_GRID = re.compile(
    r'\b(?:provinc\w*|regions?|regional|interconnect\w*)\b|จังหวัด|ภูมิภาค|เชื่อมโยง'
)
ELECTRIC_NETWORK = re.compile(
    r'\b(?:power\s+(?:grid|supply|network)|electric\w*\s+(?:supply|service|network|grid)|'
    r'(?:power\s+)?transmission\s+(?:system|network)|'
    r'redes?\s+eletricas?|suministro\s+electrico|abastecimiento\s+electrico)\b|'
    r'ระบบไฟฟ้า|จ่ายไฟ|ระบบจำหน่าย'
)
UNDERWATER = re.compile(r'\b(?:submarin\w*|subaquatic\w*|subsea|undersea|underwater|kabel\s+bawah\s+laut)\b|ใต้น้ำ|ใต้ทะเล')
UNDERGROUND = re.compile(
    r'\b(?:underground|subterrane\w*|kabel\s+bawah\s+tanah|yer\s+alti|sktt)\b|ใต้ดิน'
)
EXPLICIT_AERIAL_LINE = re.compile(
    r'\b(?:(?:overhead|aerial)\s+(?:(?:power|electric\w*|transmission|distribution)\s+)*lines?\b|'
    r'(?:linhas?|lineas?|redes?)\s+aere[ao]s?|ohl|sutt|sutet|saluran\s+udara|havai\s+(?:hat|enerji))\b|'
    r'สายส่งอากาศ|สายป้อนอากาศ|สายจำหน่ายอากาศ'
)
UNRELATED_PROCUREMENT = re.compile(
    r'\b(?:light\s*bulbs?|led\s+lamps?|street\s*light\w*|street\s+lighting|'
    r'lamparas?|lampadas?|bombillas?|alumbrado\s+publico|iluminacao\s+publica|'
    r'lampposts?|sokak\s+aydinlatma|lampu\s+(?:jalan|led)|'
    r'supermarkets?|retail\s+stores?|(?:store|shop)\s+(?:fixtures|supplies)|'
    r'tiendas?\s+minoristas?|lojas?\s+de\s+varejo|'
    r'school\s+(?:stadium|sports\s+field|gymnasium)|estadio\s+escolar|'
    r'(?:cancha|quadra)\s+(?:deportiva\s+|esportiva\s+)?escolar|internal\s+wiring)\b|'
    r'\b(?:office\s+(?:supplies|furniture)|stationery|toner|material\s+de\s+(?:escritorio|oficina|papelaria)|'
    r'moveis\s+de\s+escritorio|material\s+hospitalar|medical\s+supplies|medicamentos?|'
    r'merenda\s+escolar|school\s+meals|limpeza\s+predial|office\s+cleaning|'
    r'kirtasiye\s+malzemeleri|buro\s+mobilyalari|obat-obatan)\b|'
    r'หลอดไฟ|ไฟถนน|สนามกีฬาโรงเรียน|ซูเปอร์มาร์เก็ต|วัสดุสำนักงาน|เวชภัณฑ์'
)


def explicit_exclusion(subject: str) -> str | None:
    """Identify an incompatible procurement subject before scanning its background text."""
    primary = re.split(r'\b(?:for|para)\b', subject, maxsplit=1)[0]
    if UNRELATED_PROCUREMENT.search(subject) and not (
        (EXPLICIT_AERIAL_LINE.search(primary) or TRANSMISSION_LINE.search(primary)) and LINE_WORK.search(primary)
    ):
        return 'Explicit purchase outside the electric-line scope'
    if UNDERWATER.search(subject):
        if not (EXPLICIT_AERIAL_LINE.search(subject) and LINE_WORK.search(subject)):
            return 'Underwater scope without explicit overhead line works'
    return None


def air_insulated_substation_project(subject: str, description: str = '') -> bool:
    """Recognize a substantial AIS facility contract from normalized source text."""
    if (not SUBSTATION_ASSET.search(subject) or explicit_exclusion(subject)
            or GAS_INSULATION.search(subject) or STANDALONE_SUBSTATION_PURCHASE.search(subject)):
        return False
    # Avoid borrowing the scope of a facility for a smaller purchase made for it.
    subject_object = re.split(r'\b(?:for|para)\b', subject, maxsplit=1)[0]
    if not SUBSTATION_ASSET.search(subject_object) and not SUBSTATION_WORK.search(subject_object):
        return False
    def ratings(text):
        return {tuple(float(value.replace(',', '.')) for value in voltage.split('/'))
                for voltage in TRANSMISSION_VOLTAGE.findall(text)}

    air_ratings = set()
    construction_ratings = set()
    for clause in ['', *re.split(r'(?<=[.!?;])\s+|[\r\n]+', description)]:
        if clause and (len(clause) > 1500 or not SUBSTATION_ASSET.search(clause) or GAS_INSULATION.search(clause)):
            continue
        facility = subject + ' ' + clause
        if AIR_INSULATION.search(facility) and SUBSTATION_WORK.search(facility) and any(
            max(rating) >= 60 for rating in ratings(facility)
        ):
            return True
        if AIR_INSULATION.search(clause):
            air_ratings.update(ratings(clause))
        if SUBSTATION_WORK.search(clause):
            construction_ratings.update(ratings(clause))
    # Some notices describe the insulation type and the works in separate sentences.
    # Require the same full rating as the named facility before joining those facts.
    return any(max(rating) >= 60 for rating in ratings(subject) & air_ratings & construction_ratings)


def project_scope(text: str) -> str | None:
    """Classify line works and nearby grid leads without relying on product names."""
    if explicit_exclusion(text):
        return None
    line = EXPLICIT_AERIAL_LINE.search(text) or TRANSMISSION_LINE.search(text) or LINE.search(text)
    if line and BIRD_PROTECTION.search(text):
        return 'bird_protection'
    if (EXPLICIT_AERIAL_LINE.search(text) or TRANSMISSION_LINE.search(text)) and LINE_WORK.search(text):
        return 'transmission_works'
    if (line and LINE_WORK.search(text) or
            ELECTRIC_NETWORK.search(text) and REGIONAL_GRID.search(text) or
            GRID_SCALE.search(text) and LINE_WORK.search(text) and (VOLTAGE_LINE.search(text) or ELECTRIC_NETWORK.search(text))):
        return 'grid_lead'
    return None


ELECTRICAL_INSULATOR=re.compile(r'\b(?:(?:pin[ -]?post|spool|strain|suspension|disc|cap[ -]and[ -]pin)\s+insulators?|insulators?\s+(?:class\s+5[2367]|52[ -]))\b')
LINE_PART=re.compile(r'\b(?:(?:full[ -]?tension|non[ -]?tension)\s+sleeves?|(?:steel|wood|concrete|polymeric)\s+crossarms?|(?:aluminum|aluminium|copper|acsr|aaac)\s+(?:wire\s+)?conductors?|(?:strain|suspension)\s+clamps?)\b')
NETWORK_WORK=re.compile(r'\b(?:rebuild|reconstruct\w*|reconduct\w*|replace|replacement|upgrad\w*|construct\w*|reabilit\w*|reform\w*|reforc\w*|ampliac\w*|mejoram\w*|creacion|instal\w*)\b')
NETWORK_CONTEXT=re.compile(r'\b(?:feeders?|alimentador\w*|wood poles?|concrete poles?|servicio de (?:energia electrica|suministro electrico))\b|\b(?:og|ag|yg)\s*[/ -]\s*(?:og|ag|yg)\b[^.;]{0,60}\bsebeke\b|ปักเสา|พาดสาย|สายป้อนอากาศ')

def assess(title,description=None):
    t=norm(title);d=norm(description)
    # OECE sometimes publishes a procedure code as title and the actual
    # procurement object on the first description line. Never infer its
    # scope from the parent project title alone.
    if re.fullmatch(r'[a-z0-9 /-]{5,100}',t) and re.search(r'\d{4}',t) and re.search(r'\b(?:contratacion|adquisicion|ejecucion|suministro)\b',d):
        first=next((v.strip() for v in str(description or '').splitlines() if v.strip()),'')
        if re.match(r'^(?:contratacion|adquisicion|ejecucion|suministro)\b',norm(first)):t=norm(first)
    body=t+' '+d
    subject=re.split(r'\b(?:para (?:el|la) (?:proyecto|meta)|meta\s*:|proyecto de inversion)\b',t,maxsplit=1)[0]
    optical_ground_wire=bool(re.search(r'\bopgw\b|\bopwg\b|optical ground wire',body) and re.search(r'\bpemasangan\b|\binstal\w*|\btransmisi\b|\btransmission\b|\btransmision\b',body))
    named_local_hardware=bool(re.search(r'\b(?:grampo(?:s)? de (?:suspensao|ancoragem|tensao)|conector(?:es)? de derivacao|manga(?:s)? de emenda|amortecedor(?:es)? de vibracao|grapa(?:s)? de (?:suspension|anclaje|retencion)|conector(?:es)? de derivacion|manguito(?:s)? de empalme|amortiguador(?:es)? de vibracion|aski klemensi|gergi klemensi|izolator zinciri|klem(?:en)? (?:gantung|tarik)|rantai isolator)\b|แคลมป์แขวน|แคลมป์จับสาย|ลูกถ้วยแขวน|ลูกถ้วยแรงดึง',body))
    conductor_connector=bool(re.search(r'\bsplit[ -]bolt\s+connectors?\b',body) and re.search(r'\b(?:awg|copper|cu|aluminium|aluminum|acsr|conductor\w*)\b',body))
    def result(verdict,reason):return dict(verdict=verdict,reason=reason,method='context_rules_v3; mixed-script and network vocabulary; not LLM',confirmed_product_fit=False,overhead_or_product_explicit=bool(OVERHEAD.search(body) or INSULATOR.search(body) and (ELECTRIC.search(body) or 'ลูกถ้วย' in body) or 'guy wire' in body or FITTING.search(body) and ELECTRIC.search(body) or ELECTRICAL_INSULATOR.search(body) or LINE_PART.search(body) or conductor_connector or named_local_hardware or optical_ground_wire))
    if reason := explicit_exclusion(subject):
        return result('excluded', reason)
    # Check electrical context in the tender scope, never infer it from a buyer name/footer.
    line=bool(LINE.search(body) and (ELECTRIC.search(body) or re.search(r'\blinhas?\s+de\s+transmissao|\blineas?\s+de\s+transmision|\boverhead\s+(?:line|conductors?)|\breconduct\w*|\b(?:linha|linea)\s+aerea|\b(?:power|transmission)\s+line|\b(?:eih|sutt|sutet)\b|enerji\s+(?:iletim|nakil)|สายส่ง|สายจำหน่าย',body)));ins=bool(INSULATOR.search(body) and ELECTRIC.search(body));fitting=bool(FITTING.search(body) and ELECTRIC.search(body))
    # These are specific electrical line components, unlike generic hardware or a buyer name.
    ins=ins or 'ลูกถ้วย' in body
    fitting=fitting or 'guy wire' in body or 'อุปกรณ์สายยึดโยง' in body
    ins=ins or bool(ELECTRICAL_INSULATOR.search(body))
    fitting=fitting or bool(LINE_PART.search(body))
    if re.search(r'\b(?:contratacion|adquisicion|suministro)\s+(?:de\s+)?(?:diesel|combustible)\b',subject) and not (INSULATOR.search(subject) or FITTING.search(subject) or LINE_PART.search(subject)):
        return result('excluded','Fuel purchase for a larger electrification project is not line equipment procurement')
    if re.search(r'\b(?:consultoria de obra|servicio de consultoria)\b',subject) and re.search(r'\bsupervision\b',subject):
        return result('excluded','Supervision consultancy, not direct line works or hardware procurement')
    if re.search(r'\b(?:subestaciones? rectificadoras?|rectifier substations?)\b',t) and re.search(r'\b(?:ferroviari\w*|linea mitre|railway|railroad)\b',body) and not OVERHEAD.search(t):
        return result('excluded','Railway traction rectifier substations, not grid line construction')
    if re.search(r'\b(?:no-break|nobreak|ups)\b',t) and re.search(r'\b(?:servidores|servers?|estacion de trabajo|workstations?)\b',t) and not LINE.search(t):
        return result('excluded','UPS for IT equipment; institutional electrical grid reference is not line works')
    if re.search(r'\b(?:hydraulic cable cutter|cardiac monitor|heart monitor)\b',t):return result('excluded','Tool/medical equipment purchase; line-department reference does not establish line construction')
    if re.search(r'rede[s]? de distribuicao de (?:agua|gas)|abastecimento de agua|pocos?\s+tubulares?|sistema de bombeamento',t) and not re.search(r'(?:rede|linha)[^.;]{0,35}(?:energia eletrica|media tensao|aerea|transmissao)',body):return result('excluded','Water/gas infrastructure without an explicit electric-line scope')
    if re.search(r'fotovoltaic|microgeracao|minigeracao',t) and not re.search(r'(?:construcao|ampliacao|implantacao|remanejamento|extensao)[^.;]{0,55}(?:rede|linha)',body):return result('needs_documents','Solar generation/connection alone does not establish construction of a grid line')
    if NON_GRID.search(t) and not LINE.search(t):return result('excluded','Explicit unrelated equipment/work in project title')
    if UNDERGROUND.search(t) and not EXPLICIT_AERIAL_LINE.search(t) and not ins:
        return result('excluded', 'Underground-only title; no overhead lines or insulators identified')
    if optical_ground_wire and not (UNDERGROUND.search(t) or UNDERWATER.search(t)):
        return result('relevant','Explicit optical ground wire installation or transmission scope; verify industrial fitting requirements')
    if re.search(r'\bretenidas?\b',t) and re.search(r'\b(?:media|baja|alta)\s+(?:y\s+(?:media|baja|alta)\s+)?tension\b',t):
        return result('relevant','Explicit medium/low/high-voltage guy assembly procurement; verify product specifications')
    if re.search(r'\b(?:linha|linea)\s+aerea\b',body) :line=True
    if re.search(r'(?:ampliacion|construccion|reconstruccion)[^.;]{0,70}sistema de transporte de energia electrica',body):line=True
    if line and re.search(r'manutencao (?:corretiva|preventiva)|preventive maintenance|routine maintenance',t) and not re.search(r'reconstr|substitui|recondut|restabelec|reabilita|remanej',t):return result('needs_documents','Routine maintenance title; major line reconstruction/replacement not established')
    # Named electrical conductor hardware must not be lost simply because
    # the utility's catalogue title contains neither "line" nor "insulator".
    # Generic machine bolts alone remain ambiguous rather than verified fit.
    if named_local_hardware and ELECTRIC.search(body):
        return result('relevant','Named local-language electrical line fitting or insulator string; verify specifications')
    if conductor_connector:
        return result('relevant','Named electrical conductor connector; application and product compatibility require specifications')
    # A line reference in a pure patrol/vegetation service is not a construction opportunity.
    # Mixed contracts with explicit component supply/reconstruction remain retained for review.
    if re.search(r'\b(?:ground patrol|pemangkasan pohon|pembersihan tapak tower|vegetation management|tree trimming|bitki ortusu temizligi|agac budama)\b',t):
        if ins or fitting or re.search(r'\b(?:reconduct\w*|reconstruct\w*|rebuild|rekonduktoring|penggantian|replacement)\b',body):
            return result('needs_documents','Patrol/vegetation package also mentions line-component or reconstruction work; verify bill of materials')
        return result('excluded','Explicit patrol/vegetation service; no line construction or component supply established')
    scope = project_scope(t) or project_scope(d)
    if scope == 'transmission_works':
        return result('relevant', 'Transmission line construction, expansion or upgrade')
    if scope == 'bird_protection':
        return result('relevant', 'Bird protection equipment or work for an electrical line')
    if line or ins or fitting:return result('relevant','Explicit electric-line, electrical insulator or line-component scope')
    if air_insulated_substation_project(t,d):
        return result('needs_documents','High-voltage air-insulated substation works; confirm individual equipment requirements in the specification')
    if scope == 'grid_lead' or BIRD_PROTECTION.search(t):
        return result('needs_documents', 'Network works, regional supply or bird protection; verify the overhead line scope')
    if NETWORK_CONTEXT.search(body) and (NETWORK_WORK.search(body) or re.search(r'\b(?:yapim|tesis|tesisi)\b|ปักเสา|พาดสาย',body)):
        return result('needs_documents','Feeder/pole/network-service construction wording; exact OHL scope requires review')
    if re.search(r'\bslt\b',body) and ELECTRIC.search(body):return result('needs_documents','Official electrical project code SLT; exact line/component scope requires verification')
    if WEAK.search(body):
        if BUILDING.search(t):return result('excluded','Building electrical works without line/component scope')
        return result('needs_documents','Electric network/sector context exists; external line scope needs specifications')
    return result('excluded','No contextual evidence of electric lines, insulators or line components')
