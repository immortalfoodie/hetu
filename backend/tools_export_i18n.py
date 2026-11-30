"""Build local download translations from the same reviewed UI/catalog strings."""
import json
import os
from pathlib import Path
import re

os.environ.setdefault('HETU_SKIP_DOTENV', '1')
from app.rules import catalog, engine, composer, filings
from app.forms import specs
from app.agents import tools, starter

ROOT = Path(__file__).resolve().parents[1]


def build():
    hi = {}
    mr = json.loads((ROOT / 'frontend/i18n/mr.json').read_text(encoding='utf-8'))
    source = (ROOT / 'frontend/app.js').read_text(encoding='utf-8')
    string = r'"((?:[^"\\]|\\.)*)"'
    for match in re.finditer(r'\bt\(' + string + r'\s*,\s*' + string, source):
        en, translation = [json.loads('"' + s + '"') for s in match.groups()]
        hi[en] = translation

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if isinstance(key, str) and (key == 'en' or key.endswith('_en')) and isinstance(item, str):
                    prefix = key[:-2]
                    if value.get(prefix + 'hi'):
                        hi[item] = value[prefix + 'hi']
                    if value.get(prefix + 'mr'):
                        mr[item] = value[prefix + 'mr']
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)
    for module in (catalog, engine, composer, filings, specs, tools, starter):
        for name, value in vars(module).items():
            if not name.startswith('_') and isinstance(value, (dict, list, tuple)):
                walk(value)
    extra = {
        'Business plan': ('व्यवसाय योजना', 'व्यवसाय योजना'),
        'business plan': ('व्यवसाय योजना', 'व्यवसाय योजना'),
        'Total': ('कुल', 'एकूण'), 'Price': ('दाम', 'किंमत'),
        'Qty': ('मात्रा', 'प्रमाण'), 'Bought': ('खरीदा', 'खरेदी केले'),
        'Results': ('नतीजे', 'निकाल'), 'Cash': ('नकदी', 'रोख'),
        'Loan EMI': ('लोन की मासिक किस्त', 'कर्जाचा मासिक हप्ता'),
        'Sales assumptions': ('बिक्री के अनुमान', 'विक्रीची गृहीतके'),
        'Contingency (10%)': ('अतिरिक्त खर्च (10%)', 'अनपेक्षित खर्च (10%)'),
        'Monthly sales (full)': ('महीने की पूरी बिक्री', 'महिन्याची पूर्ण विक्री'),
        'Monthly profit (full)': ('महीने का पूरा मुनाफ़ा', 'महिन्याचा पूर्ण नफा'),
        'Own money': ('अपना पैसा', 'स्वतःचे पैसे'), 'Loan': ('लोन', 'कर्ज'),
        'MUDRA category': ('MUDRA श्रेणी', 'MUDRA श्रेणी'),
        'Gross margin': ('सकल मार्जिन', 'एकूण मार्जिन'),
        'Competitor research sheet': ('प्रतिस्पर्धी शोध पत्रक', 'स्पर्धक संशोधन पत्रक'),
        'When you visit each competitor, note': ('हर प्रतिस्पर्धी के पास जाकर लिखें', 'प्रत्येक स्पर्धकाला भेट देताना नोंदवा'),
        'Ask possible customers': ('संभावित ग्राहकों से पूछें', 'संभाव्य ग्राहकांना विचारा'),
        'Comparison table': ('तुलना तालिका', 'तुलना तक्ता'),
        'Shop place and rent agreement checklist': ('दुकान की जगह और किराया समझौते की सूची', 'दुकानाची जागा व भाडेकरार तपासणी सूची'),
        'Choosing the place': ('जगह चुनना', 'जागा निवडणे'),
        'Before signing the agreement': ('समझौते पर हस्ताक्षर करने से पहले', 'करारावर सही करण्यापूर्वी'),
        'Documents to collect': ('इकट्ठा करने वाले दस्तावेज़', 'गोळा करायची कागदपत्रे'),
        'Documents to keep ready': ('तैयार रखने वाले दस्तावेज़', 'तयार ठेवायची कागदपत्रे'),
        'Steps': ('कदम', 'पायऱ्या'), 'Source': ('स्रोत', 'स्रोत'),
        'Prepared by Hetu. Check details with the official office before acting.': ('हेतु द्वारा तैयार। कदम उठाने से पहले संबंधित कार्यालय में विवरण जाँचें।', 'हेतुने तयार केले. कृती करण्यापूर्वी संबंधित कार्यालयात तपशील तपासा.'),
        'Rate card': ('रेट कार्ड', 'दरपत्रक'),
        'Prices include taxes. Please ask for a bill.': ('दाम में कर शामिल हैं। कृपया बिल लें।', 'किमतीत कर समाविष्ट आहेत. कृपया बिल मागा.'),
        'Starter kit shopping list': ('स्टार्टर किट की खरीद सूची', 'सुरुवातीच्या किटची खरेदी यादी'),
        'Starter kit — shopping list': ('स्टार्टर किट — खरीद सूची', 'सुरुवातीचे किट — खरेदी यादी'),
        'Where to buy': ('कहाँ खरीदें', 'कुठे खरेदी करावे'),
        'Legal basis:': ('कानूनी आधार:', 'कायदेशीर आधार:'),
        'Requirement': ('आवश्यकता', 'आवश्यकता'), 'Law': ('कानून', 'कायदा'),
        'Where covered': ('कहाँ शामिल है', 'कुठे समाविष्ट आहे'), 'Done?': ('पूरा?', 'पूर्ण?'),
        'FSSAI renewal': ('FSSAI नवीनीकरण', 'FSSAI नूतनीकरण'),
        'Advance tax': ('अग्रिम कर', 'आगाऊ कर'), 'TDS return': ('TDS विवरणी', 'TDS विवरणपत्र'),
    }
    for en, (hindi, marathi) in extra.items():
        hi[en], mr[en] = hindi, marathi
    calendar_mr = {
        'gst_monthly': 'GST: दर महिन्याला GSTR-1 (11 तारीख) आणि GSTR-3B (20 तारीख)',
        'gst_qrmp': 'GST QRMP: प्रत्येक तिमाहीनंतर 22 किंवा 24 तारखेपर्यंत GSTR-3B (राज्यानुसार)',
        'itr': 'आयकर विवरणपत्र (लेखापरीक्षण नाही): 31 जुलै',
        'advance_tax': 'आगाऊ कर: 15 जून, 15 सप्टेंबर, 15 डिसेंबर, 15 मार्च',
        'tds': 'TDS विवरणपत्रे: 31 जुलै, 31 ऑक्टोबर, 31 जानेवारी, 31 मे',
        'fssai_renewal': 'FSSAI नूतनीकरण: मुदत संपण्याच्या 30 दिवस आधी आठवण',
    }
    for key, translated in calendar_mr.items():
        mr[filings.CAL_RULES[key]['en']] = translated
    return {'hi': hi, 'mr': mr}


if __name__ == '__main__':
    (ROOT / 'frontend/i18n/downloads.json').write_text(json.dumps(build(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
