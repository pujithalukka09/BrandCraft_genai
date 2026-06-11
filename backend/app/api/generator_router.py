import json
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from typing import List
from sqlalchemy.orm import Session
import google.generativeai as genai

from backend.app.database import get_db
from backend.app.models import User, SavedBrand
from backend.app.schemas import BrandRequest, BrandResponse, SavedBrandCreate, SavedBrandResponse
from backend.app.auth import get_current_user
from backend.app.config import GEMINI_API_KEY, HAS_GEMINI_KEY

router = APIRouter(prefix="/api/generator", tags=["generator"])
logger = logging.getLogger(__name__)

# Configure Gemini if key is present
if HAS_GEMINI_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

def generate_fallback_brands(req: BrandRequest) -> dict:
    """Procedural brand name generator supporting 15+ languages for offline fallbacks."""
    logger.info(f"Using localized procedural fallback brand name generator for {req.preferred_language}.")
    
    # Language-specific roots (prefixes/suffixes/words)
    language_roots = {
        "hindi": ["Uday", "Pragati", "Vikas", "Sutra", "Mitra", "Gati", "Drishti", "Kiran", "Naya", "Siddhi", "Tarang", "Jyoti", "Unnati", "Asha", "Aura"],
        "telugu": ["Siri", "Teja", "Keerthi", "Jyothi", "Chaitanya", "Veda", "Srujana", "Pragathi", "Abhyudaya", "Spoorthi", "Belaku", "Udayamu"],
        "tamil": ["Arivu", "Vetri", "Oli", "Anbu", "Pugazh", "Kural", "Theral", "Ezhil", "Kathir", "Valar", "Inbam", "Arul"],
        "kannada": ["Belaku", "Chethana", "Spandana", "Pragathi", "Spoorthi", "Udaya", "Siri", "Kiran", "Mitra", "Jyothi"],
        "malayalam": ["Kiran", "Jyothi", "Udaya", "Pragathi", "Sneha", "Kala", "Sree", "Veda", "Maitri", "Asha"],
        "marathi": ["Srujan", "Tejas", "Pragati", "Anand", "Uday", "Kiran", "Mitra", "Jyoti", "Siddhi", "Tarang"],
        "punjabi": ["Kiran", "Jyoti", "Uday", "Pragati", "Preet", "Jeet", "Sukh", "Asha", "Mitra", "Naya"],
        "bengali": ["Kiran", "Jyoti", "Uday", "Pragati", "Asha", "Mitra", "Naya", "Siddhi", "Tarang", "Anand"],
        "gujarati": ["Uday", "Pragiti", "Kiran", "Nayan", "Mitra", "Jyoti", "Siddhi", "Anand", "Asha", "Aura"],
        "urdu": ["Noor", "Iqbal", "Farhan", "Raza", "Sahar", "Dil", "Roshan", "Shaheen", "Zafar", "Umeed"],
        "spanish": ["Vida", "Fuerza", "Nueva", "Sol", "Senda", "Cresta", "Viento", "Estrella", "Salud", "Futuro", "Claro", "Paso"],
        "french": ["Avenir", "Nouvelle", "Soleil", "Force", "Esprit", "Sommet", "Elan", "Vitesse", "Clair", "Lumiere", "Etoile"],
        "german": ["Zukunft", "Kraft", "Geist", "Spitze", "Weg", "Licht", "Strom", "Kern", "Gipfel", "Stern", "Freund"],
        "japanese": ["Mirai", "Kibo", "Hikari", "Chikara", "Shin", "Zen", "Sora", "Takumi", "Sakura", "Miyabi", "Yuki", "Kaze"],
        "arabic": ["Noor", "Amal", "Sama", "Badr", "Rayan", "Zayn", "Faris", "Karim", "Yusr", "Majd", "Nibras", "Raqi"]
    }
    
    lang_key = req.preferred_language.lower()
    roots = language_roots.get(lang_key, [
        "Byte", "Synapse", "Quantum", "Apex", "Nova", "Core", "Cortex", "Nexus", "Vertex", "Flux", "Flow", "Forge", "Craft", "Labs", "Base"
    ])

    # Business-type specific word banks
    business_roots = {
        "hospital": ["Heal", "Care", "Medi", "Vita", "Cure", "Pulse", "Life", "Health", "Well", "Remedy", "Clinic", "Aid", "Hope", "Nurture", "Salve"],
        "college": ["Acad", "Scholar", "Learn", "Educare", "Wisdom", "Mentor", "Campus", "Alma", "Grad", "Knowl", "Skill", "Intellect", "Study", "Bright", "Lumen"],
        "school": ["Bright", "Little", "Young", "Learn", "Sprout", "Bloom", "Spark", "Junior", "Scholar", "Wisdom", "Step", "Grow", "Inspire", "Nurture", "Star"],
        "restaurant": ["Savor", "Feast", "Spice", "Bistro", "Taste", "Aroma", "Plate", "Dine", "Bite", "Flavor", "Crust", "Zest", "Relish", "Yum", "Palate"],
        "technology": ["Tech", "Byte", "Synapse", "Quantum", "Core", "Cortex", "Nexus", "Flux", "Grid", "Cipher", "Logic", "Code", "Pixel", "Data", "Neural"],
        "fashion": ["Vogue", "Style", "Chic", "Trend", "Glam", "Luxe", "Thread", "Stitch", "Drape", "Posh", "Couture", "Flair", "Bloom", "Velvet", "Silk"],
        "finance": ["Wealth", "Capital", "Invest", "Finova", "Profit", "Asset", "Trust", "Secure", "Equity", "Fiscal", "Prosper", "Fund", "Reserve", "Pinnacle", "Yield"],
        "real estate": ["Habitat", "Nest", "Realty", "Domain", "Abode", "Haven", "Landmark", "Brick", "Estate", "Pillar", "Cornerstone", "Hearth", "Terra", "Pinnacle", "Villa"],
        "gym": ["Flex", "Forge", "Power", "Titan", "Iron", "Pulse", "Vigor", "Peak", "Endure", "Vitae", "Surge", "Prime", "Fuel", "Grit", "Core"],
        "salon": ["Glow", "Bloom", "Lush", "Radiance", "Glam", "Sheen", "Silky", "Bliss", "Luxe", "Aura", "Polish", "Velvet", "Petal", "Shine", "Grace"],
    }

    # Match business type to specific roots
    biz_key = req.business_type.lower()
    matched_biz_roots = []
    for key, val in business_roots.items():
        if key in biz_key or biz_key in key:
            matched_biz_roots = val
            break

    # Blend language roots with business-type roots
    if matched_biz_roots:
        roots = matched_biz_roots + roots[:5]
    
    # Generic English backup roots for blending
    eng_roots = ["Apex", "Vertex", "Nova", "Core", "Nexus", "Vertex", "Flux", "Flow", "Forge", "Craft", "Labs", "Base", "Grid", "Wave", "Nest"]
    
    suffixes = ["ify", "ly", "hub", "flow", "forge", "craft", "labs", "base", "grid", "wave", "nest", "stone", "zone", "link"]
    prefixes = ["Go", "Get", "My", "The", "Open", "Smart", "Neo", "Omni", "Meta", "Ultra", "True", "Ever"]
    
    # Localization templates for meaning and tagline
    localizations = {
        "hindi": {
            "meaning": "एक सुंदर स्थानीयकृत {personality} ब्रांड नाम जो {industry} में {business_type} के लिए डिज़ाइन किया गया है, जो {country} में {audience} के लिए अनुकूलित है।",
            "tagline": "आधुनिक {industry} का आपका प्रवेश द्वार।"
        },
        "telugu": {
            "meaning": "ఒక అందమైన స్థానీకరించబడిన {personality} బ్రాండ్ పేరు, ఇది {industry} లో {business_type} కోసం రూపొందించబడింది, {country} లో {audience} కోసం ఆప్టిమైజ్ చేయబడింది.",
            "tagline": "ఆధునిక {industry} కి మీ ప్రవేశ ద్వారం."
        },
        "tamil": {
            "meaning": "ஒரு அழகான உள்ளூர்மயமாக்கப்பட்ட {personality} பிராண்ட் பெயர், இது {industry} இல் {business_type} க்காக வடிவமைக்கப்பட்டுள்ளது, {country} இல் {audience} க்காக உகந்ததாக்கப்பட்டது.",
            "tagline": "நவீன {industry} க்கான உங்கள் நுழைவாயில்."
        },
        "kannada": {
            "meaning": "ಒಂದು ಸುಂದರವಾದ ಸ್ಥಳೀಯಗೊಳಿಸಿದ {personality} ಬ್ರ್ಯಾಂಡ್ ಹೆಸರು, ಇದು {industry} ದಲ್ಲಿ {business_type} ಗಾಗಿ ವಿನ್ಯಾಸಗೊಳಿಸಲಾಗಿದೆ, {country} ದಲ್ಲಿ {audience} ಗೆ ಹೊಂದುವಂತೆ ಮಾಡಲಾಗಿದೆ.",
            "tagline": "ಆಧುನಿಕ {industry} ಗೆ ನಿಮ್ಮ ಗೇಟ್‌ವೇ."
        },
        "malayalam": {
            "meaning": "ഒരു മനോഹരമായ പ്രാദേശികവൽക്കരിച്ച {personality} ബ്രാൻഡ് നാമം, ഇത് {industry} ലെ {business_type} നായി രൂപകൽപ്പന ചെയ്‌തിരിക്കുന്നു, {country} ലെ {audience} നായി ഒപ്റ്റിമൈസ് ചെയ്‌തു.",
            "tagline": "ആധുനിക {industry} ലേക്കുള്ള നിങ്ങളുടെ ഗേറ്റ്‌വേ."
        },
        "marathi": {
            "meaning": "एक सुंदर स्थानिक {personality} ब्रँड नाव जे {industry} मधील {business_type} साठी डिझाइन केलेले आहे, जे {country} मधील {audience} साठी अनुकूलित आहे।",
            "tagline": "आधुनिक {industry} चे तुमचे प्रवेशद्वार।"
        },
        "punjabi": {
            "meaning": "ਇੱਕ ਸੁੰਦਰ ਸਥਾਨਕ {personality} ਬ੍ਰਾਂਡ ਨਾਮ ਜੋ {industry} ਵਿੱਚ {business_type} ਲਈ ਤਿਆਰ ਕੀਤਾ ਗਿਆ ਹੈ, ਜੋ {country} ਵਿੱਚ {audience} ਲਈ ਅਨੁਕੂਲਿਤ ਹੈ।",
            "tagline": "ਆਧੁਨਿਕ {industry} ਦਾ ਤੁਹਾਡਾ ਪ੍ਰਵੇਸ਼ ਦੁਆਰ।"
        },
        "bengali": {
            "meaning": "একটি সুন্দর স্থানীয়করণকৃত {personality} ব্র্যান্ড নাম যা {industry} এ {business_type} এর জন্য ডিজাইন করা হয়েছে, যা {country} তে {audience} এর জন্য অপ্টিমيز করা হয়েছে।",
            "tagline": "আধুনিক {industry} এর আপনার প্রবেশদ্বার।"
        },
        "gujarati": {
            "meaning": "એક સુંદર સ્થાનિક {personality} બ્રાન્ડ નામ જે {industry} માં {business_type} માટે ડિઝાઇન કરવામાં આવ્યું છે, જે {country} માં {audience} માટે અનુકૂળ છે.",
            "tagline": "આધુનિક {industry} નું તમારું પ્રવેશદ્વાર."
        },
        "urdu": {
            "meaning": "ایک خوبصورت مقامی {personality} برانڈ نام جو {industry} میں {business_type} کے لیے ڈیزائن کیا گیا ہے، جو {country} میں {audience} کے لیے موزوں ہے۔",
            "tagline": "جدید {industry} کا آپ کا گیٹ وے۔"
        },
        "arabic": {
            "meaning": "اسم تجاري محلي جميل يعبر عن شخصية {personality} مصمم لـ {business_type} في قطاع {industry}، ومناسب للجمهور {audience} في {country}.",
            "tagline": "بوابتك إلى {industry} الحديثة."
        },
        "spanish": {
            "meaning": "Un hermoso nombre de marca localizado y {personality} diseñado para un negocio de {business_type} en {industry}, optimizado para {audience} en {country}.",
            "tagline": "Tu puerta de entrada a la modernidad de {industry}."
        },
        "french": {
            "meaning": "Un magnifique nom de marque localisé et {personality} conçu pour un commerce de {business_type} dans le secteur {industry}, optimisé pour {audience} en {country}.",
            "tagline": "Votre porte d'entrée vers {industry} moderne."
        },
        "german": {
            "meaning": "Ein schöner lokalisierter Markenname mit der Persönlichkeit {personality}, entwickelt für {business_type} in {industry}, optimiert für {audience} in {country}.",
            "tagline": "Ihr Tor zur modernen {industry}-Welt."
        },
        "japanese": {
            "meaning": "{country}の{audience}向けに最適化された、{industry}分野の{business_type}のための{personality}なローカライズド・ブランド名。",
            "tagline": "モダンな{industry}へのゲートウェイ。"
        }
    }
    
    lang_local = localizations.get(lang_key, {
        "meaning": "A beautiful localized {personality} brand name designed for a {business_type} in the {industry} sector, optimized for target audience {audience} in {country}.",
        "tagline": "Your gateway to modern {industry}."
    })
    
    
    
    brand_list = []

    # 15 different meaning variations — each brand gets a different one
    meaning_variations = [
        "Represents trust and excellence in {business_type}, built for {audience} in {country}.",
        "A {personality} name that brings innovation to the {industry} sector for {audience}.",
        "Designed for modern {business_type} businesses, this name resonates with {audience} in {country}.",
        "A bold identity for {business_type} in {industry}, crafted to inspire {audience}.",
        "Captures the essence of {personality} values in {industry} for {audience} in {country}.",
        "A fresh and memorable brand for {business_type} targeting {audience} across {country}.",
        "Symbolizes growth and reliability for {business_type} in the {industry} space.",
        "Built to connect with {audience} who seek quality {business_type} services in {country}.",
        "A {personality} brand that stands out in the competitive {industry} market.",
        "Rooted in the values of the {industry} world, tailored for {audience} in {country}.",
        "Conveys clarity and purpose for {business_type} brands targeting {audience}.",
        "An inspiring name that signals {personality} leadership in {industry}.",
        "Speaks directly to {audience} seeking trusted {business_type} solutions in {country}.",
        "A name that blends {personality} character with {industry} expertise.",
        "Modern, clean, and built for {business_type} growth in {country}.",
    ]

    # 15 different tagline variations — each brand gets a different one
    tagline_variations = [
        "Your trusted partner in {industry}.",
        "Redefining {business_type} for {audience}.",
        "Excellence in every {industry} experience.",
        "Where {personality} meets {industry}.",
        "Built for {audience}, designed for {country}.",
        "The future of {business_type} starts here.",
        "Transforming {industry}, one step at a time.",
        "Empowering {audience} through {industry}.",
        "Quality {business_type} you can count on.",
        "Your gateway to modern {industry}.",
        "Setting new standards in {industry}.",
        "Driven by {personality}, powered by purpose.",
        "Connecting {audience} with world-class {business_type}.",
        "Innovation at the heart of {industry}.",
        "Where {audience} and {industry} come together.",
    ]

    # Generate 35 unique names
    for i in range(35):
        root = roots[i % len(roots)]

        # Vary combination style based on index
        if i % 4 == 0:
            name = f"{root}{suffixes[i % len(suffixes)]}"
        elif i % 4 == 1:
            name = f"{prefixes[i % len(prefixes)]}{root}"
        elif i % 4 == 2:
            blend_root = eng_roots[i % len(eng_roots)] if lang_key not in language_roots else roots[(i + 1) % len(roots)]
            name = f"{root}{blend_root}"
        else:
            name = f"{root}"

        clean_name = name.replace(" ", "") if i % 2 == 0 else name

        # Each brand (i) gets a DIFFERENT meaning and tagline
        meaning_template_var = meaning_variations[i % len(meaning_variations)]
        tagline_template_var = tagline_variations[i % len(tagline_variations)]

        meaning_desc = meaning_template_var.format(
            personality=req.brand_personality.lower(),
            business_type=req.business_type.lower(),
            industry=req.industry.lower(),
            audience=req.target_audience,
            country=req.country
        )
        tagline_desc = tagline_template_var.format(
            personality=req.brand_personality.lower(),
            business_type=req.business_type.lower(),
            industry=req.industry.lower(),
            audience=req.target_audience,
            country=req.country
        )

        brand_list.append({
            "name": clean_name,
            "meaning": meaning_desc,
            "tagline": tagline_desc,
            "domains": [f"{clean_name.lower().replace(' ', '')}.com", f"{clean_name.lower().replace(' ', '')}.io", f"{clean_name.lower().replace(' ', '')}.co"]
        })

    return {"brands": brand_list}

@router.post("/names", response_model=BrandResponse)
def generate_names(req: BrandRequest, current_user: User = Depends(get_current_user)):
    if not HAS_GEMINI_KEY:
        return generate_fallback_brands(req)
        
    prompt = f"""
    You are an expert branding consultant and namer.
    Generate a JSON list of exactly 35 to 45 creative brand names for the following business parameters:
    - Business Type: {req.business_type}
    - Industry: {req.industry}
    - Target Audience: {req.target_audience}
    - Brand Personality: {req.brand_personality}
    - Preferred Language for Name, Meaning, and Tagline: {req.preferred_language}
    - Target Country: {req.country}
    
    For each brand name, provide:
    1. The name (spelled appropriately in the preferred language or in roman letters if suitable).
    2. A brief description of the brand meaning or why this name works, written in the preferred language ({req.preferred_language}).
    3. A catchy tagline aligned with the brand personality, written in the preferred language ({req.preferred_language}).
    4. A list of 3 domain name ideas (e.g. name.com, name.io, name.co) that match the brand name.
    
    Return ONLY a JSON object with a single key "brands" mapping to an array of items. 
    Each item in the array MUST have the keys: "name", "meaning", "tagline", and "domains".
    
    Example output format:
    {{
      "brands": [
        {{
          "name": "ExampleBrand",
          "meaning": "Stands for reliability and growth.",
          "tagline": "Grow your dream.",
          "domains": ["examplebrand.com", "examplebrand.co", "examplebrand.io"]
        }}
      ]
    }}
    """
    
    try:
        model = genai.GenerativeModel("gemini-1.5-flash")
        response = model.generate_content(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        
        result = json.loads(response.text)
        if "brands" not in result or not isinstance(result["brands"], list):
            raise ValueError("Invalid Gemini Response format")
            
        return result
    except Exception as e:
        logger.error(f"Gemini brand generation failed: {e}. Falling back to procedural system.")
        return generate_fallback_brands(req)

@router.post("/save", response_model=SavedBrandResponse)
def save_brand(brand_data: SavedBrandCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Save the brand
    db_brand = SavedBrand(
        user_id=current_user.id,
        brand_name=brand_data.brand_name,
        industry=brand_data.industry,
        target_audience=brand_data.target_audience,
        brand_meaning=brand_data.brand_meaning,
        tagline=brand_data.tagline,
        domain_suggestions=json.dumps(brand_data.domain_suggestions)
    )
    db.add(db_brand)
    db.commit()
    db.refresh(db_brand)
    
    # Return serializable object
    return SavedBrandResponse(
        id=db_brand.id,
        brand_name=db_brand.brand_name,
        industry=db_brand.industry,
        target_audience=db_brand.target_audience,
        brand_meaning=db_brand.brand_meaning,
        tagline=db_brand.tagline,
        domain_suggestions=brand_data.domain_suggestions,
        created_at=db_brand.created_at
    )

@router.get("/saved", response_model=List[SavedBrandResponse])
def get_saved_brands(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    brands = db.query(SavedBrand).filter(SavedBrand.user_id == current_user.id).all()
    
    response_list = []
    for b in brands:
        try:
            domains = json.loads(b.domain_suggestions)
        except Exception:
            domains = []
            
        response_list.append(
            SavedBrandResponse(
                id=b.id,
                brand_name=b.brand_name,
                industry=b.industry,
                target_audience=b.target_audience,
                brand_meaning=b.brand_meaning,
                tagline=b.tagline,
                domain_suggestions=domains,
                created_at=b.created_at
            )
        )
    return response_list

@router.delete("/saved/{brand_id}")
def delete_saved_brand(brand_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    brand = db.query(SavedBrand).filter(SavedBrand.id == brand_id, SavedBrand.user_id == current_user.id).first()
    if not brand:
        raise HTTPException(status_code=404, detail="Saved brand not found")
        
    db.delete(brand)
    db.commit()
    return {"message": "Brand deleted successfully"}
