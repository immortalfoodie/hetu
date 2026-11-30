"""Grounded regulatory corpus + lightweight pure-Python hybrid retrieval (BM25 + char-ngram cosine).

Zero external ML dependencies — runs in <5 MB RAM on 2 vCPU / 2 GB hosts while supporting
English, Hindi (Devanagari), Marathi (Devanagari), and Hinglish regulatory queries with exact clause citations.
"""
from collections import Counter
import math
import re

REGULATORY_CHUNKS: list[dict] = [
    {
        "id": "cgst_s22_goods",
        "act": "CGST Act, 2017",
        "clause": "Section 22(1) — Goods Turnover Threshold",
        "topics": ["gst", "retail", "manufacturing", "turnover", "books", "grocery", "clothing"],
        "text_en": "Businesses supplying taxable goods generally need GST registration once aggregate yearly turnover exceeds ₹40 lakh (₹20 lakh in Telangana, Puducherry, Meghalaya, Sikkim, Arunachal Pradesh, Uttarakhand; ₹10 lakh in Manipur, Mizoram, Nagaland, Tripura).",
        "text_hi": "कर योग्य सामान बेचने वाले व्यवसायों को आमतौर पर सालाना बिक्री ₹40 लाख पार होने पर GST पंजीकरण चाहिए (कुछ राज्यों में ₹20 लाख और पूर्वोत्तर राज्यों में ₹10 लाख)।",
        "text_mr": "करपात्र वस्तू विकणाऱ्या व्यवसायांना साधारणपणे वार्षिक उलाढाल ₹40 लाख ओलांडल्यावर GST नोंदणी लागते (काही राज्यांत ₹20 लाख आणि ईशान्य राज्यांत ₹10 लाख).",
        "keywords_multi": "gst turnover threshold 40 lakh 20 lakh 10 lakh cgst section 22 goods limit जीएसटी सीमा टर्नओवर विक्री उलाढाल",
        "source": {"title": "CGST Act, 2017 — Section 22", "url": "https://cbic-gst.gov.in"},
    },
    {
        "id": "cgst_s22_services",
        "act": "CGST Act, 2017",
        "clause": "Section 22(1) — Services Turnover Threshold",
        "topics": ["gst", "service", "salon", "repair", "tailoring", "coaching", "food_outlet"],
        "text_en": "Service providers (salons, repair shops, coaching centres, restaurants/food outlets) must register for GST once aggregate yearly turnover exceeds ₹20 lakh (₹10 lakh in Manipur, Mizoram, Nagaland, Tripura).",
        "text_hi": "सेवा व्यवसायों (सैलून, रिपेयर, कोचिंग, खाने की दुकान) को सालाना बिक्री ₹20 लाख से अधिक होने पर GST पंजीकरण ज़रूरी है (विशेष पूर्वोत्तर राज्यों में ₹10 लाख)।",
        "text_mr": "सेवा व्यवसायांना (सलून, दुरुस्ती, कोचिंग, खाद्य व्यवसाय) वार्षिक उलाढाल ₹20 लाख ओलांडल्यास GST नोंदणी आवश्यक आहे (विशेष राज्यांत ₹10 लाख).",
        "keywords_multi": "gst service threshold 20 lakh salon repair coaching restaurant food सेवा जीएसटी मर्यादा",
        "source": {"title": "CGST Act, 2017 — Section 22", "url": "https://cbic-gst.gov.in"},
    },
    {
        "id": "cgst_s23_exempt",
        "act": "CGST Act, 2017 & CBIC Notification 2/2017-CT(Rate)",
        "clause": "Section 23 — Exempt Supplies (Books, Fresh Milk, Farm Produce)",
        "topics": ["gst", "books", "dairy", "poultry", "exempt", "stationery"],
        "text_en": "Under CGST Section 23, a business dealing exclusively in GST-exempt goods (such as printed books or fresh/unprocessed milk) does not need GST registration. However, adding taxable items such as notebooks, stationery, gifts, or toys makes the business a mixed supplier subject to Section 22/24 limits.",
        "text_hi": "CGST धारा 23 के तहत केवल GST-मुक्त सामान (जैसे छपी किताबें या ताज़ा दूध) बेचने पर GST पंजीकरण नहीं चाहिए। लेकिन नोटबुक, स्टेशनरी, गिफ़्ट या खिलौने साथ बेचने पर कर-योग्य बिक्री मानी जाती है और सीमा/ऑनलाइन नियम लागू होते हैं।",
        "text_mr": "CGST कलम 23 नुसार फक्त GST-मुक्त वस्तू (उदा. छापील पुस्तके किंवा ताजे दूध) विकल्यास GST नोंदणी लागत नाही. पण वह्या, स्टेशनरी, भेटवस्तू किंवा खेळणी विकल्यास करपात्र वस्तूंचे नियम लागू होतात.",
        "keywords_multi": "books notebooks stationery gifts toys exempt gst section 23 notification 2/2017 milk dairy किताब पुस्तक नोटबुक स्टेशनरी दूध",
        "source": {"title": "CBIC GST Rate Notifications (2/2017-CT(Rate))", "url": "https://cbic-gst.gov.in"},
    },
    {
        "id": "cgst_s24_ecom",
        "act": "CGST Act, 2017",
        "clause": "Section 24(ix) — E-Commerce Marketplace Sellers",
        "topics": ["gst", "online", "ecommerce", "ondc"],
        "text_en": "Under CGST Section 24, selling taxable goods through e-commerce operators (marketplaces) generally triggers mandatory GST registration regardless of turnover; check current small-seller intra-state composition/exemption notifications before listing.",
        "text_hi": "CGST धारा 24 के अनुसार ऑनलाइन मार्केटप्लेस पर कर-योग्य सामान बेचने पर आमतौर पर टर्नओवर की परवाह किए बिना GST पंजीकरण ज़रूरी होता है।",
        "text_mr": "CGST कलम 24 नुसार ऑनलाइन मार्केटप्लेसद्वारे करपात्र वस्तू विकल्यास उलाढालीची मर्यादा न पाहता सामान्यतः GST नोंदणी आवश्यक असते.",
        "keywords_multi": "ecommerce online marketplace amazon flipkart meesho ondc section 24 mandatory gst ऑनलाइन मार्केटप्लेस जीएसटी",
        "source": {"title": "CGST Act, 2017 — Section 24", "url": "https://www.gst.gov.in"},
    },
    {
        "id": "cgst_s10_composition",
        "act": "CGST Act, 2017",
        "clause": "Section 10 — Composition Levy",
        "topics": ["gst", "composition", "tax"],
        "text_en": "Small eligible businesses below the Composition threshold can opt for flat-rate quarterly tax with simpler returns, but cannot claim input tax credit (ITC) and cannot supply taxable goods through e-commerce operators collecting TCS.",
        "text_hi": "छोटे पात्र व्यवसाय कंपोज़िशन योजना चुनकर कम तय दर से तिमाही कर भर सकते हैं, पर इसमें इनपुट टैक्स क्रेडिट (ITC) नहीं मिलता और ई-कॉमर्स ऑपरेटर से सामान बेचने की सीमाएँ हैं।",
        "text_mr": "पात्र छोटे व्यवसाय कंपोझिशन योजनेत कमी दराने तिमाही कर भरू शकतात, पण इनपुट टॅक्स क्रेडिट मिळत नाही.",
        "keywords_multi": "composition scheme gst section 10 itc input tax credit quarterly कंपोज़िशन जीएसटी",
        "source": {"title": "GST Portal — Composition Scheme", "url": "https://www.gst.gov.in"},
    },
    {
        "id": "udyam_msme",
        "act": "MSME Development Act / Notification S.O. 2119(E)",
        "clause": "Udyam Registration (Micro, Small & Medium Enterprises)",
        "topics": ["udyam", "msme", "mudra", "retail", "manufacturing", "service", "dairy"],
        "text_en": "Udyam registration on udyamregistration.gov.in is free, paperless, and uses Aadhaar + PAN. It unlocks MSME priority-sector bank lending, MUDRA/credit-guarantee support, and delayed-payment protection; retail and wholesale traders are also eligible for priority lending.",
        "text_hi": "udyamregistration.gov.in पर उद्यम पंजीकरण पूरी तरह मुफ़्त और ऑनलाइन है (आधार + पैन से)। इससे बैंक लोन में प्राथमिकता, सरकारी योजनाएँ और भुगतान सुरक्षा मिलती है।",
        "text_mr": "udyamregistration.gov.in वर उद्यम नोंदणी मोफत आणि ऑनलाइन आहे (आधार + पॅनद्वारे). यामुळे बँक कर्जात प्राधान्य आणि MSME योजनांचे फायदे मिळतात.",
        "keywords_multi": "udyam msme free registration aadhaar pan priority lending uam उद्यम नोंदणी पंजीकरण मोफत मुफ़्त",
        "source": {"title": "Udyam Registration Portal (Ministry of MSME)", "url": "https://udyamregistration.gov.in"},
    },
    {
        "id": "fssai_basic",
        "act": "Food Safety and Standards Act, 2006 (FoSCoS)",
        "clause": "Basic Registration (Form A) — Petty Food Business",
        "topics": ["fssai", "food_outlet", "grocery", "dairy", "poultry"],
        "text_en": "Every food business — including tiffin centres, bakeries, sweet shops, kirana stores selling packaged food, and milk vendors selling directly to consumers — needs FSSAI registration before opening. Small petty food operators qualify for Basic Registration (Form A, ₹100/year).",
        "text_hi": "हर खाने के व्यवसाय — टिफ़िन, बेकरी, मिठाई, पैकेटबंद खाना बेचने वाली किराना दुकान और सीधे ग्राहकों को दूध बेचने वाली डेयरी — को शुरू करने से पहले FSSAI पंजीकरण (बेसिक फ़ॉर्म A, ₹100/वर्ष) ज़रूरी है।",
        "text_mr": "प्रत्येक खाद्य व्यवसायाला — टिफिन, बेकरी, मिठाई, पॅकेज्ड अन्न विकणारे किराणा दुकान आणि थेट दूध विकणारी डेअरी — सुरू करण्यापूर्वी FSSAI नोंदणी (फॉर्म A, ₹100/वर्ष) आवश्यक आहे.",
        "keywords_multi": "fssai foscos form a 100 rupee food licence basic registration dairy milk kirana bakery tiffin खाद्य परवाना लाइसेंस",
        "source": {"title": "FSSAI FoSCoS Licensing Portal", "url": "https://foscos.fssai.gov.in"},
    },
    {
        "id": "fssai_state_central",
        "act": "FSSAI FoSCoS Eligibility Rules (01.04.2026)",
        "clause": "State vs Central FSSAI Licence",
        "topics": ["fssai", "food_outlet", "online"],
        "text_en": "Higher-turnover food businesses require a State Licence (Form B). Operating your own e-commerce food store or supplying across multiple states triggers a Central FSSAI Licence; listing only as a local restaurant on third-party delivery apps generally follows your premise turnover tier.",
        "text_hi": "बड़े खाद्य व्यवसायों को राज्य लाइसेंस (फ़ॉर्म B) चाहिए। अपनी ई-कॉमर्स वेबसाइट से खाना बेचने या कई राज्यों में सप्लाई करने पर केंद्रीय FSSAI लाइसेंस लगता है।",
        "text_mr": "मोठ्या खाद्य व्यवसायांना राज्य परवाना (फॉर्म B) लागतो. स्वतःच्या ऑनलाइन स्टोअरवरून अन्न विक्री किंवा आंतरराज्य पुरवठा असल्यास केंद्रीय FSSAI परवाना लागतो.",
        "keywords_multi": "fssai state central licence form b cloud kitchen ecommerce food delivery एफएसएसएआई राज्य केंद्रीय परवाना",
        "source": {"title": "FSSAI FoSCoS Kind of Business Eligibility", "url": "https://foscos.fssai.gov.in"},
    },
    {
        "id": "mudra_loan",
        "act": "Pradhan Mantri MUDRA Yojana (PMMY)",
        "clause": "Collateral-Free Micro Credit (Shishu to Tarun Plus)",
        "topics": ["mudra", "loan", "dairy", "retail", "service", "manufacturing", "scheme"],
        "text_en": "PM MUDRA offers collateral-free business loans up to ₹20 lakh via banks/NBFCs: Shishu (up to ₹50,000), Kishore (₹50,000–₹5 lakh), Tarun (₹5–10 lakh), and Tarun Plus (₹10–20 lakh for borrowers who repaid a previous Tarun loan). Covers manufacturing, trading, services, and agri-allied like dairy.",
        "text_hi": "PM मुद्रा योजना में बिना गारंटी ₹20 लाख तक का लोन मिलता है: शिशु (₹50,000 तक), किशोर (₹50,000–5 लाख), तरुण (₹5–10 लाख) और तरुण प्लस (₹10–20 लाख)। डेयरी, दुकान, सेवा और निर्माण सभी शामिल हैं।",
        "text_mr": "PM मुद्रा योजनेतून तारणाशिवाय ₹20 लाखांपर्यंत व्यवसाय कर्ज मिळते: शिशु (₹50,000 पर्यंत), किशोर (₹50,000–5 लाख), तरुण (₹5–10 लाख) आणि तरुण प्लस (₹10–20 लाख).",
        "keywords_multi": "mudra loan collateral free shishu kishore tarun plus 20 lakh bank credit dairy shop मुद्रा कर्ज लोन बिना गारंटी",
        "source": {"title": "Pradhan Mantri MUDRA Yojana", "url": "https://www.mudra.org.in"},
    },
    {
        "id": "pmegp_subsidy",
        "act": "Prime Minister's Employment Generation Programme (PMEGP)",
        "clause": "KVIC Margin-Money Subsidy (15%–35%)",
        "topics": ["pmegp", "subsidy", "loan", "manufacturing", "service", "food_outlet", "scheme"],
        "text_en": "PMEGP provides 15%–35% margin-money capital subsidy (higher for rural areas and special categories like women/SC/ST/OBC) for NEW manufacturing and eligible service projects. Existing businesses and pure retail trading/reselling shops are generally not eligible.",
        "text_hi": "PMEGP नई विनिर्माण और पात्र सेवा इकाइयों को परियोजना लागत पर 15%–35% मार्जिन मनी सब्सिडी देती है (ग्रामीण और विशेष वर्गों में अधिक)। पुराने व्यवसाय और केवल खरीद-बिक्री वाली दुकानें आमतौर पर पात्र नहीं हैं।",
        "text_mr": "PMEGP नवीन उत्पादन आणि पात्र सेवा प्रकल्पांना प्रकल्प खर्चावर 15%–35% मार्जिन मनी अनुदान (सब्सिडी) देते. फक्त खरेदी-विक्री करणारी किराणा/किरकोळ दुकाने सामान्यतः पात्र नसतात.",
        "keywords_multi": "pmegp kvic subsidy margin money 15 35 percent manufacturing service trading negative list सब्सिडी अनुदान",
        "source": {"title": "PMEGP Portal (KVIC)", "url": "https://www.kviconline.gov.in"},
    },
    {
        "id": "standup_india",
        "act": "Stand-Up India Scheme",
        "clause": "Greenfield Loans ₹10 Lakh to ₹1 Crore",
        "topics": ["standup", "loan", "scheme", "women", "sc", "st"],
        "text_en": "Stand-Up India facilitates bank loans between ₹10 lakh and ₹1 crore for setting up a NEW (greenfield) enterprise by at least one SC/ST or woman entrepreneur (age 18+) in manufacturing, services, trading, or agri-allied sectors.",
        "text_hi": "स्टैंड-अप इंडिया में SC/ST और/या महिला उद्यमियों (आयु 18+) को नए उद्यम के लिए ₹10 लाख से ₹1 करोड़ तक का बैंक लोन मिलता है।",
        "text_mr": "स्टँड-अप इंडिया योजनेत SC/ST किंवा महिला उद्योजकांना (वय 18+) नवीन व्यवसायासाठी ₹10 लाख ते ₹1 कोटीपर्यंत बँक कर्ज मिळते.",
        "keywords_multi": "standup stand-up india 10 lakh 1 crore woman female sc st greenfield महिला कर्ज",
        "source": {"title": "Stand-Up India", "url": "https://www.standupmitra.in"},
    },
    {
        "id": "pmfme_food",
        "act": "PMFME Scheme (Ministry of Food Processing Industries)",
        "clause": "Credit-Linked Subsidy for Micro Food Processing & ODOP",
        "topics": ["pmfme", "food_outlet", "dairy", "subsidy", "scheme"],
        "text_en": "PMFME supports micro food processing units (such as paneer, ghee, pickles, spices, bakery, sweets) with credit-linked capital subsidy and training, with priority for One District One Product (ODOP) items.",
        "text_hi": "PMFME सूक्ष्म खाद्य प्रसंस्करण इकाइयों (पनीर, घी, अचार, मसाले, मिठाई, बेकरी) को पूँजी सब्सिडी और प्रशिक्षण देती है, जिसमें 'एक ज़िला एक उत्पाद' (ODOP) को प्राथमिकता मिलती है।",
        "text_mr": "PMFME सूक्ष्म अन्न प्रक्रिया उद्योगांना (पनीर, तूप, लोणचे, मसाले, मिठाई, बेकरी) भांडवली अनुदान व प्रशिक्षण देते.",
        "keywords_multi": "pmfme food processing paneer ghee pickle bakery odop subsidy खाद्य प्रक्रिया अनुदान",
        "source": {"title": "PMFME (MoFPI)", "url": "https://pmfme.mofpi.gov.in"},
    },
    {
        "id": "kcc_dairy",
        "act": "Kisan Credit Card — Animal Husbandry & Fisheries (DAHD)",
        "clause": "Working Capital Credit for Dairy & Poultry",
        "topics": ["kcc", "dairy", "poultry", "loan", "scheme"],
        "text_en": "Dairy and poultry farmers can get a Kisan Credit Card (KCC) for Animal Husbandry through their bank branch to cover recurring working-capital costs like fodder, feed, veterinary care, and animal upkeep.",
        "text_hi": "डेयरी और मुर्गीपालन करने वाले किसान चारा, दाना और पशु इलाज के कार्यशील खर्च के लिए बैंक से पशुपालन किसान क्रेडिट कार्ड (KCC) ले सकते हैं।",
        "text_mr": "डेअरी आणि कुक्कुटपालन करणारे शेतकरी चारा, खाद्य व पशुवैद्यकीय खर्चासाठी बँकेतून पशुपालन किसान क्रेडिट कार्ड (KCC) घेऊ शकतात.",
        "keywords_multi": "kcc kisan credit card animal husbandry dairy fodder feed cattle poultry किसान क्रेडिट कार्ड डेअरी चारा",
        "source": {"title": "Dept. of Animal Husbandry & Dairying (DAHD)", "url": "https://dahd.gov.in"},
    },
    {
        "id": "shops_establishments",
        "act": "State Shops & Establishments Acts",
        "clause": "Commercial Premises Registration (within ~30 days)",
        "topics": ["shop_est", "shop", "retail", "service", "food_outlet", "rent"],
        "text_en": "Any business operating a physical shop, office, salon, coaching centre, or commercial kitchen must register or file an online intimation under its state's Shops & Establishments Act, typically within 30 days of opening. Rent agreements must allow commercial use and usually need a landlord NOC.",
        "text_hi": "किसी भी भौतिक दुकान, दफ़्तर, सैलून, कोचिंग या रसोई के लिए खुलने के लगभग 30 दिन के अंदर राज्य के दुकान एवं स्थापना कानून में पंजीकरण या सूचना ज़रूरी है। किराया अनुबंध में व्यावसायिक उपयोग और मकान मालिक की NOC होनी चाहिए।",
        "text_mr": "कोणतेही दुकान, ऑफिस, सलून, कोचिंग किंवा व्यावसायिक स्वयंपाकघर सुरू केल्यापासून सुमारे 30 दिवसांत राज्याच्या दुकान व आस्थापना कायद्याखाली नोंदणी आवश्यक असते.",
        "keywords_multi": "shop establishment act gumasta labour department commercial rent agreement noc 30 days दुकान नोंदणी गुमास्ता भाडे करार",
        "source": {"title": "Ministry of Labour & Employment", "url": "https://labour.gov.in"},
    },
    {
        "id": "municipal_trade_licence",
        "act": "Municipal Corporation / Council Trade Licence Rules",
        "clause": "Local Body Permission for Commercial Shops",
        "topics": ["trade_licence", "shop", "retail", "food_outlet"],
        "text_en": "Most municipal corporations and councils require a local Trade Licence for commercial shops and food outlets before or shortly after opening, renewed annually. Requirements and area-based fees depend on your city ward office.",
        "text_hi": "ज़्यादातर नगर निगम और परिषद दुकान खोलने के लिए वार्षिक ट्रेड लाइसेंस माँगते हैं; नियम और शुल्क आपके शहर के वार्ड/नगर निकाय पर निर्भर हैं।",
        "text_mr": "बहुतेक महानगरपालिका व नगरपरिषदा दुकानांसाठी वार्षिक ट्रेड लायसन्स मागतात.",
        "keywords_multi": "trade licence municipal corporation ward office commercial shop renewal ट्रेड लाइसेंस नगर निगम महानगरपालिका",
        "source": {"title": "Ministry of Labour & Employment", "url": "https://labour.gov.in"},
    },
    {
        "id": "epf_20_staff",
        "act": "Employees' Provident Funds & Miscellaneous Provisions Act, 1952",
        "clause": "Mandatory Employer Registration at 20+ Employees",
        "topics": ["epf", "staff", "employees", "payroll"],
        "text_en": "Once an establishment reaches 20 or more employees, employer registration with EPFO (via Shram Suvidha) is mandatory, with monthly PF contributions due by the 15th of the following month.",
        "text_hi": "जब व्यवसाय में कर्मचारियों की संख्या 20 या उससे अधिक हो जाए, तो EPFO में नियोक्ता पंजीकरण और हर महीने की 15 तारीख़ तक PF जमा करना अनिवार्य है।",
        "text_mr": "व्यवसायात 20 किंवा अधिक कर्मचारी झाल्यावर EPFO नोंदणी आणि दरमहा 15 तारखेपर्यंत PF भरणे बंधनकारक आहे.",
        "keywords_multi": "epf epfo provident fund 20 employees staff workers shram suvidha 15th कर्मचारी कामगार पीएफ",
        "source": {"title": "EPFO — Employees' Provident Fund Organisation", "url": "https://www.epfindia.gov.in"},
    },
    {
        "id": "esi_10_staff",
        "act": "Employees' State Insurance Act, 1948",
        "clause": "Mandatory ESIC Registration at 10+ Employees",
        "topics": ["esi", "staff", "employees", "payroll"],
        "text_en": "In ESI-notified areas, establishments employing 10 or more persons (within wage limits) must register with ESIC for employee medical and cash benefits, with monthly contributions due by the 15th.",
        "text_hi": "ESI-अधिसूचित क्षेत्रों में 10 या अधिक कर्मचारियों पर ESIC पंजीकरण और हर महीने की 15 तारीख़ तक अंशदान अनिवार्य है।",
        "text_mr": "ESI अधिसूचित क्षेत्रात 10 किंवा अधिक कर्मचारी असल्यास ESIC नोंदणी आणि दरमहा 15 तारखेपर्यंत योगदान अनिवार्य आहे.",
        "keywords_multi": "esi esic 10 employees staff workers health insurance 15th कर्मचारी कामगार ईएसआय",
        "source": {"title": "ESIC — Employees' State Insurance Corporation", "url": "https://www.esic.gov.in"},
    },
    {
        "id": "professional_tax_state",
        "act": "State Professional Tax Acts",
        "clause": "State-Specific Employer & Self-Employed Enrolment",
        "topics": ["prof_tax", "staff", "state"],
        "text_en": "States such as Maharashtra, Karnataka, Gujarat, Madhya Pradesh, West Bengal, Tamil Nadu, Telangana, and Andhra Pradesh levy Professional Tax. Employers must deduct and remit it from staff salaries, and self-employed proprietors may also need enrolment depending on state thresholds.",
        "text_hi": "महाराष्ट्र, कर्नाटक, गुजरात, मध्य प्रदेश, पश्चिम बंगाल, तमिलनाडु आदि राज्यों में व्यवसाय कर (Professional Tax) लगता है — वेतन देने पर काटना और जमा करना होता है।",
        "text_mr": "महाराष्ट्र, कर्नाटक, गुजरात, मध्य प्रदेश आदी राज्यांत व्यवसाय कर (Professional Tax) लागू आहे; कर्मचाऱ्यांच्या पगारातून कपात व स्व-नोंदणी राज्य नियमांनुसार करावी लागते.",
        "keywords_multi": "professional tax ptrc ptec maharashtra karnataka gujarat mp state salary व्यवसाय कर प्रोफेशनल टॅक्स",
        "source": {"title": "Ministry of Labour & Employment", "url": "https://labour.gov.in"},
    },
    {
        "id": "pharmacy_drug_licence",
        "act": "Drugs and Cosmetics Act, 1940 & Rules",
        "clause": "Retail Drug Licence & Registered Pharmacist",
        "topics": ["pharmacy", "drug_licence"],
        "text_en": "A medical store cannot sell medicines without a Retail Drug Licence issued by the State Drug Controller, a registered pharmacist present on the premises, minimum shop area compliance, and cold-storage (2–8 °C) for vaccines/insulin.",
        "text_hi": "मेडिकल स्टोर बिना राज्य औषधि नियंत्रक के खुदरा ड्रग लाइसेंस, पंजीकृत फ़ार्मासिस्ट और निर्धारित फ़्रिज/जगह की शर्तों के दवाइयाँ नहीं बेच सकता।",
        "text_mr": "मेडिकल स्टोअरसाठी राज्य औषध नियंत्रकाचा किरकोळ ड्रग परवाना, नोंदणीकृत फार्मासिस्ट आणि योग्य साठवणूक बंधनकारक आहे.",
        "keywords_multi": "pharmacy medical store chemist drug licence cdsco pharmacist medicine दवा दुकान मेडिकल ड्रग लाइसेंस",
        "source": {"title": "CDSCO", "url": "https://cdsco.gov.in"},
    },
    {
        "id": "ecom_consumer_rules",
        "act": "Consumer Protection (E-Commerce) Rules, 2020",
        "clause": "Store Policies, Returns & Grievance Officer",
        "topics": ["policies", "online", "ecommerce", "ondc"],
        "text_en": "Online sellers must prominently display return, refund, exchange, shipping, privacy terms, total price breakup, country of origin, and the name/contact of a Grievance Officer (acknowledge complaints within 48 hours, resolve within 1 month).",
        "text_hi": "ऑनलाइन विक्रेताओं को अपनी वेबसाइट/स्टोर पर वापसी, रिफ़ंड, गोपनीयता नीति, कुल कीमत और शिकायत अधिकारी (Grievance Officer) का विवरण दिखाना ज़रूरी है।",
        "text_mr": "ऑनलाइन विक्रेत्यांनी परतावा, रिफंड, गोपनीयता धोरण आणि तक्रार निवारण अधिकाऱ्याचा तपशील स्पष्टपणे प्रसिद्ध करणे आवश्यक आहे.",
        "keywords_multi": "ecommerce rules consumer protection grievance officer return refund privacy policy ऑनलाइन नीतियाँ तक्रार अधिकारी",
        "source": {"title": "Consumer Protection (E-Commerce) Rules, 2020", "url": "https://consumeraffairs.nic.in"},
    },
    {
        "id": "copyright_rule70",
        "act": "Copyright Act, 1957 & Copyright Rules, 2013",
        "clause": "Rule 70 — Form XIV Application & Co-Author NOC",
        "topics": ["copyright", "creator"],
        "text_en": "Under Rule 70 of the Copyright Rules 2013, Form XIV must be signed by the applicant. One application covers one original work (literary, musical, artistic, software, film, or sound recording); if there are co-authors or the author is different from the applicant, a written No Objection Certificate (NOC) is required.",
        "text_hi": "कॉपीराइट नियम 2013 के नियम 70 के तहत फ़ॉर्म XIV पर आवेदक को स्वयं हस्ताक्षर करना होता है। यदि सह-लेखक हैं या आवेदक लेखक से अलग है, तो लिखित अनापत्ति प्रमाणपत्र (NOC) ज़रूरी है।",
        "text_mr": "कॉपीराइट नियम 2013 च्या नियम 70 नुसार फॉर्म XIV वर अर्जदाराने स्वतः स्वाक्षरी करणे आवश्यक आहे; सह-लेखक असल्यास लेखी ना-हरकत प्रमाणपत्र (NOC) लागते.",
        "keywords_multi": "copyright form xiv rule 70 creator author noc software book song painting कॉपीराइट फॉर्म 14 लेखक",
        "source": {"title": "Copyright Rules, 2013 — Rule 70", "url": "https://indiankanoon.org/doc/140435564/"},
    },
    {
        "id": "trademark_s145_handoff",
        "act": "Trade Marks Act, 1999 & Patents Act, 1970",
        "clause": "Section 145 — Licensed Agents & Advocates",
        "topics": ["trademark", "patent", "handoff"],
        "text_en": "Under Section 145 of the Trade Marks Act (and Sections 127/129 of the Patents Act), acting before the Registrar for someone else is reserved for registered trademark/patent agents or advocates. Similarly, company/LLP incorporation and statutory audits require a practising CA/CS.",
        "text_hi": "ट्रेडमार्क अधिनियम की धारा 145 के अनुसार किसी और के लिए ट्रेडमार्क दाखिल करना पंजीकृत एजेंट या वकील तक सीमित है; कंपनी निगमन और ऑडिट के लिए CA/CS ज़रूरी हैं।",
        "text_mr": "ट्रेडमार्क कायदा कलम 145 नुसार नोंदणीकृत ट्रेडमार्क एजंट किंवा वकीलच इतरांसाठी ट्रेडमार्क दाखल करू शकतात; कंपनी नोंदणी व ऑडिटसाठी CA/CS लागतात.",
        "keywords_multi": "trademark patent incorporation roc audit ca cs advocate agent section 145 ट्रेडमार्क पेटेंट वकील सीए",
        "source": {"title": "Trade Marks Act — Section 145", "url": "https://www.iplaw.in/section-145-agents/"},
    },
    {
        "id": "dpdp_privacy",
        "act": "Digital Personal Data Protection Act, 2023 & UIDAI Guidelines",
        "clause": "Purpose Limitation, Erasure & Aadhaar Masking",
        "topics": ["privacy", "dpdp", "aadhaar", "consent"],
        "text_en": "Personal data must be collected only with clear, purpose-specific consent, minimised to what the task needs, and erased once the purpose is served. Under UIDAI rules, full Aadhaar numbers must never be stored permanently without an Aadhaar Data Vault; display masked XXXX-XXXX-1234 and verify offline via UIDAI Secure QR RSA-SHA256 signatures.",
        "text_hi": "DPDP अधिनियम 2023 के तहत व्यक्तिगत डेटा केवल स्पष्ट उद्देश्य-आधारित सहमति से लिया जाए, कम से कम रखा जाए, और काम पूरा होते ही मिटाया जाए। UIDAI नियमों के अनुसार पूरा आधार नंबर स्थायी रूप से स्टोर न करें।",
        "text_mr": "DPDP कायदा 2023 नुसार वैयक्तिक डेटा फक्त स्पष्ट हेतू-आधारित संमतीने घ्यावा आणि काम पूर्ण झाल्यावर नष्ट करावा. UIDAI नियमांनुसार पूर्ण आधार क्रमांक कायमचा साठवू नये.",
        "keywords_multi": "dpdp aadhaar uidai secure qr privacy consent erasure masking data vault आधार गोपनीयता संमती सहमति",
        "source": {"title": "MeitY — DPDP Act & UIDAI Offline Verification", "url": "https://www.meity.gov.in"},
    },
]

# Multilingual concept expansion (Hindi / Marathi / Hinglish -> canonical English retrieval concepts)
CONCEPT_EXPANSIONS: dict[str, list[str]] = {
    "जीएसटी": ["gst", "cgst", "tax"],
    "कर": ["gst", "tax", "professional"],
    "टैक्स": ["gst", "tax", "professional"],
    "किराया": ["rent", "shop", "establishment", "premises"],
    "भाडे": ["rent", "shop", "establishment", "premises"],
    "कर्ज": ["loan", "mudra", "standup", "kcc"],
    "लोन": ["loan", "mudra", "standup", "kcc"],
    "सब्सिडी": ["subsidy", "pmegp", "pmfme"],
    "अनुदान": ["subsidy", "pmegp", "pmfme"],
    "परवाना": ["licence", "fssai", "trade", "drug"],
    "लाइसेंस": ["licence", "fssai", "trade", "drug"],
    "लायसन्स": ["licence", "fssai", "trade", "drug"],
    "उद्यम": ["udyam", "msme"],
    "नोंदणी": ["registration", "udyam", "gst", "fssai", "shops"],
    "पंजीकरण": ["registration", "udyam", "gst", "fssai", "shops"],
    "पुस्तक": ["books", "exempt", "cgst"],
    "पुस्तके": ["books", "exempt", "cgst"],
    "किताब": ["books", "exempt", "cgst"],
    "किताबें": ["books", "exempt", "cgst"],
    "नोटबुक": ["notebooks", "stationery", "taxable", "gst"],
    "वह्या": ["notebooks", "stationery", "taxable", "gst"],
    "स्टेशनरी": ["stationery", "taxable", "gst"],
    "डेअरी": ["dairy", "milk", "kcc", "fssai"],
    "डेयरी": ["dairy", "milk", "kcc", "fssai"],
    "दूध": ["dairy", "milk", "fssai"],
    "गाय": ["dairy", "kcc"],
    "भैंस": ["dairy", "kcc"],
    "म्हैस": ["dairy", "kcc"],
    "कर्मचारी": ["employees", "staff", "epf", "esi"],
    "कामगार": ["employees", "staff", "epf", "esi"],
    "दुकान": ["shop", "establishment", "trade", "premises"],
    "ऑनलाइन": ["online", "ecommerce", "section", "policies"],
    "कॉपीराइट": ["copyright", "form", "rule", "noc"],
    "ट्रेडमार्क": ["trademark", "section", "agent"],
    "गोपनीयता": ["privacy", "dpdp", "consent", "aadhaar"],
    "आधार": ["aadhaar", "udyam", "dpdp", "qr"],
    "खाद्य": ["food", "fssai", "pmfme"],
    "खाना": ["food", "fssai", "pmfme"],
    "अन्न": ["food", "fssai", "pmfme"],
    "मेडिकल": ["pharmacy", "drug", "pharmacist"],
    "दवा": ["pharmacy", "drug", "pharmacist"],
    "औषध": ["pharmacy", "drug", "pharmacist"],
    "ब्रेक": ["breakeven", "profit"],
    "doodh": ["dairy", "milk", "fssai"],
    "dukan": ["shop", "establishment", "trade"],
    "kiraya": ["rent", "shop", "premises"],
    "karz": ["loan", "mudra"],
    "kitab": ["books", "exempt", "gst"],
    "kamgar": ["employees", "staff", "epf", "esi"],
}

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u0900-\u097f]+")


def _tokens(text: str, expand: bool = True) -> list[str]:
    raw = _TOKEN_RE.findall((text or "").lower())
    out = list(raw)
    if expand:
        for tok in raw:
            if tok in CONCEPT_EXPANSIONS:
                out.extend(CONCEPT_EXPANSIONS[tok])
            else:
                for k, exps in CONCEPT_EXPANSIONS.items():
                    if len(k) >= 3 and tok.startswith(k):
                        out.extend(exps)
    return out


def _char_ngrams(text: str) -> Counter:
    clean = " ".join(_tokens(text, expand=True))
    padded = f" {clean} "
    grams = Counter()
    for n in (3, 4):
        for i in range(max(0, len(padded) - n + 1)):
            grams[padded[i:i + n]] += 1
    return grams


def _doc_text(c: dict) -> str:
    return " ".join([c["act"], c["clause"], c["text_en"], c["text_hi"], c["text_mr"], c["keywords_multi"], " ".join(c["topics"])])


# Precompute index once at import (~24 small docs -> <1 ms, negligible memory)
_DOC_TOKENS = [_tokens(_doc_text(c), expand=False) for c in REGULATORY_CHUNKS]
_DOC_TF = [Counter(t) for t in _DOC_TOKENS]
_DOC_LEN = [max(1, len(t)) for t in _DOC_TOKENS]
_AVG_LEN = sum(_DOC_LEN) / max(1, len(_DOC_LEN))
_N = len(REGULATORY_CHUNKS)
_DF: Counter = Counter()
for tf in _DOC_TF:
    for term in tf:
        _DF[term] += 1
_IDF = {term: math.log(1.0 + (_N - df + 0.5) / (df + 0.5)) for term, df in _DF.items()}

_DOC_NGRAMS = [_char_ngrams(_doc_text(c)) for c in REGULATORY_CHUNKS]
_NG_DF: Counter = Counter()
for g in _DOC_NGRAMS:
    for k in g:
        _NG_DF[k] += 1
_NG_IDF = {k: math.log((1.0 + _N) / (1.0 + df)) + 1.0 for k, df in _NG_DF.items()}
_DOC_VEC = []
for g in _DOC_NGRAMS:
    w = {k: (1.0 + math.log(v)) * _NG_IDF.get(k, 1.0) for k, v in g.items()}
    norm = math.sqrt(sum(x * x for x in w.values())) or 1.0
    _DOC_VEC.append({k: val / norm for k, val in w.items()})


def _bm25_score(q_toks: list[str], idx: int, k1: float = 1.5, b: float = 0.75) -> float:
    tf = _DOC_TF[idx]
    dl = _DOC_LEN[idx]
    score = 0.0
    for term in set(q_toks):
        f = tf.get(term, 0)
        if f == 0:
            continue
        idf = _IDF.get(term, 0.0)
        score += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / _AVG_LEN))
    return score


def _semantic_score(q_vec: dict[str, float], idx: int) -> float:
    dv = _DOC_VEC[idx]
    return sum(val * dv.get(k, 0.0) for k, val in q_vec.items())


def retrieve(query: str, venture: str | None = None, profile: dict | None = None, top_k: int = 6) -> list[dict]:
    """Hybrid BM25 + semantic char-ngram cosine retrieval over curated Indian regulatory clauses."""
    q_toks = _tokens(query, expand=True)
    if not q_toks:
        return []
    q_grams = _char_ngrams(query)
    q_raw = {k: (1.0 + math.log(v)) * _NG_IDF.get(k, 1.0) for k, v in q_grams.items() if k in _NG_IDF}
    q_norm = math.sqrt(sum(x * x for x in q_raw.values())) or 1.0
    q_vec = {k: v / q_norm for k, v in q_raw.items()}

    bm25_raw = [_bm25_score(q_toks, i) for i in range(_N)]
    max_bm25 = max(bm25_raw) or 1.0
    sem_raw = [_semantic_score(q_vec, i) for i in range(_N)]
    max_sem = max(sem_raw) or 1.0

    context_topics = set()
    if venture:
        context_topics.add(venture)
    if profile:
        for key in ("category", "sector", "channel"):
            if profile.get(key):
                context_topics.add(profile[key])

    scored = []
    for i, c in enumerate(REGULATORY_CHUNKS):
        nb = bm25_raw[i] / max_bm25
        ns = sem_raw[i] / max_sem
        boost = 0.08 if context_topics & set(c["topics"]) else 0.0
        hybrid = 0.6 * nb + 0.4 * ns + boost
        if bm25_raw[i] <= 0.0 and sem_raw[i] <= 0.05:
            continue
        scored.append((hybrid, nb, ns, c))
    scored.sort(key=lambda x: -x[0])
    return [{
        "id": c["id"],
        "act": c["act"],
        "clause": c["clause"],
        "text_en": c["text_en"],
        "text_hi": c["text_hi"],
        "text_mr": c["text_mr"],
        "source": c["source"],
        "score": round(hyb, 3),
        "bm25": round(nb, 3),
        "semantic": round(ns, 3),
    } for hyb, nb, ns, c in scored[:top_k]]
