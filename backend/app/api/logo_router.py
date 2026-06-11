import io
import os
import uuid
import logging
import asyncio
import random
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
import httpx
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

from backend.app.database import get_db
from backend.app.models import User, GeneratedLogo
from backend.app.schemas import LogoRequest, LogoResponse
from backend.app.auth import get_current_user
from backend.app.config import HUGGINGFACE_API_KEY, HAS_HF_KEY, UPLOADS_DIR

# ReportLab imports for PDF generation
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image as RLImage, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

router = APIRouter(prefix="/api/logo", tags=["logo"])
logger = logging.getLogger(__name__)

HF_SDXL_URL = "https://api-inference.huggingface.co/models/stabilityai/stable-diffusion-xl-base-1.0"

def draw_procedural_logo(brand_name: str, industry: str, style: str, color_theme: str, logo_type: str, seed: int) -> Image.Image:
    """Generates a premium styled logo procedurally using Pillow. Highly varied designs based on seed (0-11)."""
    # Setup canvas (800x800 for high resolution)
    img = Image.new("RGBA", (800, 800), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    
    # Parse color theme
    color_map = {
        "pink": ((255, 229, 236), (255, 128, 150), (216, 27, 96)),
        "peach": ((255, 235, 220), (255, 180, 140), (230, 90, 40)),
        "gold": ((255, 248, 220), (212, 175, 55), (140, 110, 20)),
        "rose gold": ((255, 240, 245), (183, 110, 121), (120, 60, 70)),
        "dark": ((30, 30, 36), (60, 60, 72), (216, 27, 96)),
        "blue": ((224, 242, 254), (14, 165, 233), (3, 105, 161)),
        "green": ((220, 252, 231), (34, 197, 94), (21, 128, 61)),
        "purple": ((243, 232, 255), (168, 85, 247), (109, 40, 217)),
    }
    
    color_key = color_theme.lower()
    selected_theme = color_map.get("pink") # default
    for k, v in color_map.items():
        if k in color_key:
            selected_theme = v
            break
            
    bg_light, primary_color, accent_color = selected_theme
    
    # 1. VARIED BACKGROUND DESIGNS (0-3 styles)
    bg_style = seed % 6
    if bg_style == 0:
        # Diagonal Linear Gradient
        for y in range(800):
            blend = y / 800.0
            r = int(bg_light[0] * (1 - blend) + 255 * blend)
            g = int(bg_light[1] * (1 - blend) + 255 * blend)
            b = int(bg_light[2] * (1 - blend) + 255 * blend)
            draw.line([(0, y), (800, y)], fill=(r, g, b, 255))
    elif bg_style == 1:
        # Solid Dark metallic background
        dark_color = (24, 24, 28, 255) if "dark" not in color_key else (18, 18, 20, 255)
        draw.rectangle([0, 0, 800, 800], fill=dark_color)
    elif bg_style == 2:
        # Solid white background with colored outer border
        draw.rectangle([0, 0, 800, 800], fill=(255, 255, 255, 255))
        draw.rectangle([20, 20, 780, 780], fill=None, outline=accent_color, width=4)
    elif bg_style == 3:
        # Radial Gradient (Simulated)
        cx, cy = 400, 400
        for r_val in range(600, 0, -4):
            blend = r_val / 600.0
            r = int(bg_light[0] * blend + 255 * (1 - blend))
            g = int(bg_light[1] * blend + 255 * (1 - blend))
            b = int(bg_light[2] * blend + 255 * (1 - blend))
            draw.ellipse([cx-r_val, cy-r_val, cx+r_val, cy+r_val], fill=(r, g, b, 255))
    elif bg_style == 4:
        # Soft two-tone horizontal split
        draw.rectangle([0, 0, 800, 400], fill=(255, 255, 255, 255))
        draw.rectangle([0, 400, 800, 800], fill=(bg_light[0], bg_light[1], bg_light[2], 255))
    elif bg_style == 5:
        # Diagonal color block
        draw.rectangle([0, 0, 800, 800], fill=(255, 255, 255, 255))
        draw.polygon([(0, 800), (800, 0), (800, 800)], fill=(bg_light[0], bg_light[1], bg_light[2], 255))
    # Determine colors to use for foreground based on background brightness
    is_dark_bg = (bg_style == 1)
    text_color = accent_color if not is_dark_bg else bg_light
    sub_color = primary_color if not is_dark_bg else primary_color
    if is_dark_bg and "dark" in color_key:
        text_color = (255, 180, 190) # Pink text on dark
        sub_color = (255, 229, 236)
        
    initials = brand_name[:2].upper() if len(brand_name) >= 2 else brand_name[:1].upper()
    
    # Fonts loading fallback
    try:
        font_paths = [
            "C:\\Windows\\Fonts\\Georgia.ttf",
            "C:\\Windows\\Fonts\\calibri.ttf",
            "C:\\Windows\\Fonts\\arial.ttf",
            "C:\\Windows\\Fonts\\segoeui.ttf"
        ]
        font_file = "arial.ttf"
        for path in font_paths:
            if os.path.exists(path):
                font_file = path
                break
                
        # Use different font styles based on seed to change visual aesthetics
        if seed % 3 == 0 and os.path.exists("C:\\Windows\\Fonts\\Georgia.ttf"):
            font_file = "C:\\Windows\\Fonts\\Georgia.ttf" # Serif
        elif seed % 3 == 1 and os.path.exists("C:\\Windows\\Fonts\\segoeui.ttf"):
            font_file = "C:\\Windows\\Fonts\\segoeui.ttf" # Sans-serif
            
        font_initials = ImageFont.truetype(font_file, 200)
        font_brand = ImageFont.truetype(font_file, 55)
        font_sub = ImageFont.truetype(font_file, 24)
    except Exception:
        font_initials = ImageFont.load_default()
        font_brand = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    cx, cy = 400, 310
    
    # 2. DRASTICALLY VARIED FOREGROUND ICON DESIGNS (0-7)
    design_type = seed % 12
    
    if design_type == 0:
        # Classical Circular Monogram
        draw.ellipse([cx-140, cy-140, cx+140, cy+140], fill=None, outline=text_color, width=6)
        draw.ellipse([cx-125, cy-125, cx+125, cy+125], fill=None, outline=sub_color, width=2)
        draw.text((cx, cy - 15), initials, fill=text_color, anchor="mm", font=font_initials)
    elif design_type == 1:
        # Minimalist Triangle Vector
        draw.regular_polygon((cx, cy, 140), 3, rotation=0, fill=None, outline=text_color, width=10)
        draw.regular_polygon((cx, cy, 90), 3, rotation=180, fill=sub_color)
    elif design_type == 2:
        # Startup Overlapping Circles
        draw.ellipse([cx-110, cy-90, cx+20, cy+40], fill=(primary_color[0], primary_color[1], primary_color[2], 160))
        draw.ellipse([cx-20, cy-40, cx+110, cy+90], fill=(accent_color[0], accent_color[1], accent_color[2], 160))
        draw.ellipse([cx-40, cy-40, cx+40, cy+40], fill=(255, 255, 255, 200))
        try:
            icon_font = ImageFont.truetype(font_file, 65)
        except Exception:
            icon_font = font_sub
        draw.text((cx, cy), initials, fill=text_color, anchor="mm", font=icon_font)
    elif design_type == 3:
        # Ornate Hexagon Badge
        draw.regular_polygon((cx, cy, 140), 6, rotation=30, fill=None, outline=text_color, width=8)
        draw.regular_polygon((cx, cy, 120), 6, rotation=30, fill=None, outline=sub_color, width=2)
        draw.text((cx, cy - 15), initials, fill=text_color, anchor="mm", font=font_initials)
    elif design_type == 4:
        # Minimalist Abstract Line Wreath
        import math
        for angle in range(0, 360, 45):
            rad = math.radians(angle)
            x1 = cx + int(100 * math.cos(rad))
            y1 = cy + int(100 * math.sin(rad))
            draw.ellipse([x1-15, y1-15, x1+15, y1+15], fill=sub_color)
        draw.ellipse([cx-70, cy-70, cx+70, cy+70], fill=None, outline=text_color, width=4)
        try:
            icon_font = ImageFont.truetype(font_file, 90)
        except Exception:
            icon_font = font_sub
        draw.text((cx, cy - 5), initials, fill=text_color, anchor="mm", font=icon_font)
    elif design_type == 5:
        # Modern Shield / Protection Emblem
        shield_pts = [
            (cx - 120, cy - 120), (cx + 120, cy - 120),
            (cx + 120, cy + 20), (cx, cy + 150),
            (cx - 120, cy + 20)
        ]
        draw.polygon(shield_pts, fill=None, outline=text_color, width=8)
        draw.polygon([(p[0], p[1]) for p in shield_pts], fill=None, outline=sub_color, width=2)
        draw.text((cx, cy - 15), initials, fill=text_color, anchor="mm", font=font_initials)
    elif design_type == 6:
        # Botanical Circle (Mehndi/Floral inspired vector)
        draw.ellipse([cx-130, cy-130, cx+130, cy+130], fill=None, outline=sub_color, width=4)
        # Draw floral radial leaves
        import math
        for leaf in range(8):
            rad = math.radians(leaf * 45)
            lx = cx + int(130 * math.cos(rad))
            ly = cy + int(130 * math.sin(rad))
            draw.ellipse([lx-10, ly-10, lx+10, ly+10], fill=text_color)
        draw.text((cx, cy - 15), initials, fill=text_color, anchor="mm", font=font_initials)
    elif design_type == 7:
        # Tech Square / Circuit Grid
        draw.rectangle([cx-120, cy-120, cx+120, cy+120], fill=None, outline=text_color, width=8)
        draw.line([(cx-120, cy), (cx+120, cy)], fill=sub_color, width=2)
        draw.line([(cx, cy-120), (cx, cy+120)], fill=sub_color, width=2)
        draw.rectangle([cx-60, cy-60, cx+60, cy+60], fill=(255,255,255,255))
        try:
            icon_font = ImageFont.truetype(font_file, 90)
        except Exception:
            icon_font = font_sub
        draw.text((cx, cy), initials, fill=text_color, anchor="mm", font=icon_font)

    elif design_type == 8:
        # Diamond Luxury Emblem
        import math
        pts = [(cx, cy-150), (cx+150, cy), (cx, cy+150), (cx-150, cy)]
        draw.polygon(pts, fill=None, outline=text_color, width=8)
        inner_pts = [(cx, cy-100), (cx+100, cy), (cx, cy+100), (cx-100, cy)]
        draw.polygon(inner_pts, fill=None, outline=sub_color, width=3)
        try:
            icon_font = ImageFont.truetype(font_file, 90)
        except Exception:
            icon_font = font_sub
        draw.text((cx, cy - 5), initials, fill=text_color, anchor="mm", font=icon_font)

    elif design_type == 9:
        # Star Badge
        import math
        points = []
        for k in range(10):
            angle = math.radians(k * 36 - 90)
            r_val = 140 if k % 2 == 0 else 70
            points.append((cx + int(r_val * math.cos(angle)), cy + int(r_val * math.sin(angle))))
        draw.polygon(points, fill=None, outline=text_color, width=6)
        try:
            icon_font = ImageFont.truetype(font_file, 90)
        except Exception:
            icon_font = font_sub
        draw.text((cx, cy - 5), initials, fill=text_color, anchor="mm", font=icon_font)

    elif design_type == 10:
        # Rounded Square (App Icon Style)
        draw.rounded_rectangle([cx-130, cy-130, cx+130, cy+130], radius=40, fill=None, outline=text_color, width=8)
        draw.rounded_rectangle([cx-105, cy-105, cx+105, cy+105], radius=30, fill=None, outline=sub_color, width=3)
        try:
            icon_font = ImageFont.truetype(font_file, 120)
        except Exception:
            icon_font = font_sub
        draw.text((cx, cy - 5), initials, fill=text_color, anchor="mm", font=icon_font)

    elif design_type == 11:
        # Cross / Plus Modern Icon
        import math
        bar_w = 35
        draw.rectangle([cx - bar_w, cy - 140, cx + bar_w, cy + 140], fill=text_color)
        draw.rectangle([cx - 140, cy - bar_w, cx + 140, cy + bar_w], fill=text_color)
        draw.rectangle([cx - bar_w + 6, cy - 140 + 6, cx + bar_w - 6, cy + 140 - 6], fill=sub_color)
        draw.rectangle([cx - 140 + 6, cy - bar_w + 6, cx + 140 - 6, cy + bar_w - 6], fill=sub_color)

    # 3. TEXT POSITIONS
    text_y = 560
    draw.text((cx, text_y), brand_name, fill=text_color, anchor="mm", font=font_brand)
    
    # Subtitle (Industry / Tagline)
    sub_text = industry.upper()
    draw.text((cx, text_y + 60), sub_text, fill=sub_color, anchor="mm", font=font_sub)
    
    # Sparkle / Line decorations at the bottom
    draw.line([(cx-200, text_y + 60), (cx-90, text_y + 60)], fill=text_color, width=2)
    draw.line([(cx+90, text_y + 60), (cx+200, text_y + 60)], fill=text_color, width=2)

    return img

async def generate_sd_logo(prompt: str, seed: int) -> bytes:
    """Queries Hugging Face serverless Stable Diffusion XL endpoint."""
    headers = {
        "Authorization": f"Bearer {HUGGINGFACE_API_KEY}",
        "X-Use-Cache": "false"
    }
    payload = {
        "inputs": prompt,
        "parameters": {
            "seed": seed
        }
    }
    
    async with httpx.AsyncClient(timeout=45.0) as client:
        response = await client.post(HF_SDXL_URL, headers=headers, json=payload)
        if response.status_code != 200:
            raise Exception(f"HF API Error: {response.text}")
        return response.content

@router.post("/generate", response_model=List[LogoResponse])
async def generate_logos(
    req: LogoRequest,
    count: int = Query(default=12, ge=8, le=16),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    logo_list = []
    
    # Construct base prompt for Stable Diffusion
    sd_prompt = (
        f"A premium {req.logo_type} logo for a brand named '{req.brand_name}' in the {req.industry} industry. "
        f"Style: {req.style}. Colors: {req.colors}. Minimalist, vector art, high resolution, 8k, graphic design, "
        f"isolated on solid background."
    )
    
    # We will generate logos. If API key is available, we try SD XL. If it fails or is missing, we use Pillow.
    for i in range(count):
        logo_uuid = str(uuid.uuid4())
        filename = f"logo_{logo_uuid}.png"
        file_path = os.path.join("backend", "uploads", filename)
        abs_file_path = os.path.join(UPLOADS_DIR, filename)
        
        success = False
        
        # 1. Proactively try Pollinations AI (free public high-quality image generator, no key required)
        import urllib.parse
        pollinations_success = False
        
        for attempt in range(3):
            try:
                seed_val = random.randint(0, 999999)
                refined_prompt = (
                    f"A professional premium vector logo for a brand named '{req.brand_name}' in the {req.industry} industry. "
                    f"Style: {req.style}. Colors: {req.colors}. Blueprint: {req.logo_type}. Minimalist, corporate identity, graphic design, "
                    f"clean shapes, isolated on a clean background, vector outline, 8k resolution, flat icon, variation {i+1}"
                )
                encoded_prompt = urllib.parse.quote(refined_prompt)
                pollinations_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=800&height=800&nologo=true&seed={seed_val}"
                
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.get(pollinations_url)
                    if resp.status_code == 200 and len(resp.content) > 1000:
                        with open(abs_file_path, "wb") as f:
                            f.write(resp.content)
                        success = True
                        pollinations_success = True
                        logger.info(f"Successfully generated logo via Pollinations AI for variant {i+1} on attempt {attempt+1}")
                        break
                    elif resp.status_code == 402:
                        logger.warning(f"Pollinations AI queue full (402) on attempt {attempt+1}. Sleeping 2.5s...")
                        await asyncio.sleep(2.5)
                    else:
                        logger.warning(f"Pollinations AI returned status {resp.status_code} on attempt {attempt+1}. Sleeping 1.5s...")
                        await asyncio.sleep(1.5)
            except Exception as e:
                logger.error(f"Pollinations AI attempt {attempt+1} failed with exception: {e}")
                await asyncio.sleep(1.5)
                
        # Sleep slightly after success to let remote queue clear
        if pollinations_success:
            await asyncio.sleep(0.5)
            
        # 2. Try Hugging Face SDXL as secondary option
        if not success and HUGGINGFACE_API_KEY:
            try:
                # Add slight variation to prompt per iteration
                iter_prompt = f"{sd_prompt}, variation {i+1}, unique emblem."
                seed_val = random.randint(0, 999999)
                img_bytes = await generate_sd_logo(iter_prompt, seed_val)
                
                # Verify it is a valid image
                img = Image.open(io.BytesIO(img_bytes))
                img.save(abs_file_path, "PNG")
                success = True
            except Exception as e:
                logger.error(f"Hugging Face SD logo generation failed: {e}. Falling back to Pillow.")
        
        # Procedural fallback
        if not success:
            try:
                img = draw_procedural_logo(
                    brand_name=req.brand_name,
                    industry=req.industry,
                    style=req.style,
                    color_theme=req.colors,
                    logo_type=req.logo_type,
                    seed=i
                )
                img.save(abs_file_path, "PNG")
                success = True
            except Exception as e:
                logger.error(f"Pillow logo generation failed completely: {e}")
                continue
        
        if success:
            # Save metadata to DB
            db_logo = GeneratedLogo(
                user_id=current_user.id,
                brand_name=req.brand_name,
                file_path=file_path,
                style=req.style,
                colors=req.colors,
                logo_type=req.logo_type
            )
            db.add(db_logo)
            db.commit()
            db.refresh(db_logo)
            
            logo_list.append(db_logo)
            
    if not logo_list:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate any logos."
        )
        
    return logo_list

@router.get("/gallery", response_model=List[LogoResponse])
def get_gallery(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    logos = db.query(GeneratedLogo).filter(GeneratedLogo.user_id == current_user.id).order_by(GeneratedLogo.created_at.desc()).all()
    return logos

@router.delete("/delete/{logo_id}")
def delete_logo(logo_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    logo = db.query(GeneratedLogo).filter(GeneratedLogo.id == logo_id, GeneratedLogo.user_id == current_user.id).first()
    if not logo:
        raise HTTPException(status_code=404, detail="Logo not found")
        
    # Delete local file if it exists
    from backend.app.config import BASE_DIR
    full_path = BASE_DIR.parent / logo.file_path
    if full_path.exists():
        try:
            full_path.unlink()
        except Exception as e:
            logger.error(f"Could not delete file {full_path}: {e}")
            
    db.delete(logo)
    db.commit()
    return {"message": "Logo deleted successfully"}

@router.get("/download/{logo_id}/{img_format}")
def download_logo(logo_id: int, img_format: str, db: Session = Depends(get_db)):
    # Serve without auth dependency so download links are simple standard links in browser
    logo = db.query(GeneratedLogo).filter(GeneratedLogo.id == logo_id).first()
    if not logo:
        raise HTTPException(status_code=404, detail="Logo asset not found")
        
    from backend.app.config import BASE_DIR
    file_path = BASE_DIR.parent / logo.file_path
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Logo file not found on server disk")
        
    img_format = img_format.lower()
    
    # 1. Return PNG
    if img_format == "png":
        return FileResponse(
            path=str(file_path),
            media_type="image/png",
            filename=f"{logo.brand_name.replace(' ', '_')}_logo.png"
        )
        
    # 2. Return JPG
    elif img_format == "jpg" or img_format == "jpeg":
        try:
            img = Image.open(file_path)
            # Convert RGBA to RGB for JPEG save
            if img.mode == "RGBA":
                background = Image.new("RGB", img.size, (255, 255, 255))
                background.paste(img, mask=img.split()[3]) # 3 is alpha channel
                img = background
            else:
                img = img.convert("RGB")
                
            buffer = io.BytesIO()
            img.save(buffer, "JPEG", quality=95)
            buffer.seek(0)
            return StreamingResponse(
                buffer,
                media_type="image/jpeg",
                headers={"Content-Disposition": f"attachment; filename={logo.brand_name.replace(' ', '_')}_logo.jpg"}
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to convert logo to JPEG: {e}")
            
    # 3. Compile ReportLab PDF sheet
    elif img_format == "pdf":
        try:
            buffer = io.BytesIO()
            # Standard Letter page
            doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=50, leftMargin=50, topMargin=50, bottomMargin=50)
            
            # Setup styles
            styles = getSampleStyleSheet()
            title_style = ParagraphStyle(
                name="TitleStyle",
                parent=styles["Title"],
                fontName="Helvetica-Bold",
                fontSize=26,
                leading=30,
                textColor=colors.HexColor("#d81b60"),
                spaceAfter=15
            )
            meta_style = ParagraphStyle(
                name="MetaStyle",
                parent=styles["Normal"],
                fontName="Helvetica",
                fontSize=12,
                leading=16,
                textColor=colors.HexColor("#555555"),
                alignment=1 # Center
            )
            
            elements = []
            
            # Add Brand Header
            elements.append(Paragraph(f"BrandCraft Identity Sheet", title_style))
            elements.append(Paragraph(f"<b>Brand Name:</b> {logo.brand_name} | <b>Style:</b> {logo.style} | <b>Logo Type:</b> {logo.logo_type}", meta_style))
            elements.append(Spacer(1, 20))
            
            # Add logo image (resized for PDF grid - 350x350pt)
            logo_width, logo_height = 300, 300
            elements.append(RLImage(str(file_path), width=logo_width, height=logo_height))
            elements.append(Spacer(1, 20))
            
            # Add decorative border and specifications grid
            spec_data = [
                ["Property", "Value"],
                ["Brand Name", logo.brand_name],
                ["Associated Industry", logo.logo_type],
                ["Selected Colors", logo.colors],
                ["Aesthetic Style", logo.style],
                ["Generated Date", logo.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")]
            ]
            t = Table(spec_data, colWidths=[150, 250])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#ffe5ec")),
                ('TEXTCOLOR', (0,0), (-1,0), colors.HexColor("#d81b60")),
                ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
                ('BOTTOMPADDING', (0,0), (-1,-1), 8),
                ('TOPPADDING', (0,0), (-1,-1), 8),
                ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#ffe5ec")),
                ('ALIGN', (0,0), (-1,-1), 'CENTER'),
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ]))
            elements.append(t)
            
            doc.build(elements)
            buffer.seek(0)
            return StreamingResponse(
                buffer,
                media_type="application/pdf",
                headers={"Content-Disposition": f"attachment; filename={logo.brand_name.replace(' ', '_')}_identity_sheet.pdf"}
            )
        except Exception as e:
            logger.error(f"Failed to generate PDF: {e}")
            raise HTTPException(status_code=500, detail=f"Failed to compile PDF Identity Sheet: {e}")
            
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported download format '{img_format}'")
