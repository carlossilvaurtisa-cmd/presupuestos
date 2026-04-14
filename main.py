from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, Any
import uvicorn

app = FastAPI(title="Split-Cost App API")

# Configurar CORS para permitir peticiones desde el frontend local
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # En producción, especificar dominios exactos
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# RATE_CARD completo con precios ficticios en CLP
RATE_CARD: Dict[str, Dict[str, Dict[str, float]]] = {
    "Pre-Produccion": {
        "Guion": {"unitario": 500000, "jornadas_default": 5},
        "Director": {"unitario": 1200000, "jornadas_default": 10},
        "Productor Ejecutivo": {"unitario": 800000, "jornadas_default": 10},
        "Scouting": {"unitario": 300000, "jornadas_default": 3},
        "Casting": {"unitario": 400000, "jornadas_default": 2},
    },
    "Crew": {
        "Asistente Dirección": {"unitario": 600000, "jornadas_default": 10},
        "DF": {"unitario": 900000, "jornadas_default": 10},
        "Foquista": {"unitario": 700000, "jornadas_default": 8},
        "Gaffer": {"unitario": 650000, "jornadas_default": 10},
        "Sonidista": {"unitario": 550000, "jornadas_default": 10},
        "Arte": {"unitario": 500000, "jornadas_default": 8},
        "Maquillaje": {"unitario": 450000, "jornadas_default": 8},
    },
    "Gear": {
        "Kit Cámara 4K": {"unitario": 800000, "jornadas_default": 10},
        "Set Ópticas": {"unitario": 400000, "jornadas_default": 10},
        "Monitoreo": {"unitario": 200000, "jornadas_default": 10},
        "Kit Luces": {"unitario": 500000, "jornadas_default": 10},
        "Kit Sonido": {"unitario": 300000, "jornadas_default": 10},
        "Drone": {"unitario": 600000, "jornadas_default": 5},
    },
    "Talento_Arte": {
        "Actores": {"unitario": 300000, "jornadas_default": 5},
        "Extras": {"unitario": 50000, "jornadas_default": 1},
        "Locución": {"unitario": 250000, "jornadas_default": 1},
        "Arriendo Locaciones": {"unitario": 1000000, "jornadas_default": 3},
    },
    "Logistica": {
        "Catering": {"racion": 15000, "jornadas_default": 10},  # Especial: por persona x ración
        "Van Pasajeros": {"unitario": 200000, "jornadas_default": 10},
        "Camión Equipos": {"unitario": 300000, "jornadas_default": 10},
    },
    "Post_Produccion": {
        "Ingesta": {"unitario": 200000, "jornadas_default": 3},
        "Editor Offline": {"unitario": 700000, "jornadas_default": 15},
        "Colorista": {"unitario": 800000, "jornadas_default": 10},
        "Diseño Sonoro": {"unitario": 500000, "jornadas_default": 8},
        "VFX": {"unitario": 900000, "jornadas_default": 7},
    }
}

class ItemInput(BaseModel):
    categoria: str
    item: str
    cantidad: float = 1.0
    jornadas: float = 1.0
    personas: float = 1.0  # Solo para catering

class SceneInput(BaseModel):
    """Modelo para análisis de escenas"""
    descripcion: str = ""
    locacion: str  # Interior/Exterior/Estudio
    clima: str  # Día/Noche/Atardecer
    tecnica_camara: list[str]  # ["Cámara en mano", "Trípode", ...]
    audio: str  # Sonido Directo/Solo FX/Voice Over
    actores: int = 0
    extras: int = 0

class ScenesAnalysisInput(BaseModel):
    escenas: list[SceneInput]

class CalculationInput(BaseModel):
    items: list[ItemInput]
    overhead_pct: float = 12.0
    imprevistos_pct: float = 8.0
    fee_pct: float = 20.0
    iva_enabled: bool = False

@app.get("/api/rate-card")
async def get_rate_card():
    """Endpoint para obtener el RATE_CARD completo"""
    return {"rate_card": RATE_CARD}

@app.post("/api/analyze-scenes")
async def analyze_scenes(input_data: ScenesAnalysisInput):
    """Analiza escenas y devuelve sugerencias automáticas para RATE_CARD"""
    num_escenas = len(input_data.escenas)
    
    # Estimaciones simples
    jornadas_estimate = max(1, round(num_escenas / 5))  # 5 escenas ≈ 1 día
    
    # Gear auto-detect
    drone_used = any("Drone" in escena.tecnica_camara for escena in input_data.escenas)
    gimbal_used = any("Gimbal" in t or "Ronin" in t for escena in input_data.escenas for t in escena.tecnica_camara)
    highspeed_used = any("High-Speed" in escena.tecnica_camara for escena in input_data.escenas)
    
    gear_auto = {
        "Gear/Drone": 1 if drone_used else 0,
        "Gear/Gimbal/Ronin": 1 if gimbal_used else 0,
    }
    
    # Talento max across scenes
    max_actores = max((escena.actores for escena in input_data.escenas), default=0)
    max_extras = max((escena.extras for escena in input_data.escenas), default=0)
    
    # Crew jornadas base
    crew_jornadas = jornadas_estimate
    
    return {
        "num_escenas": num_escenas,
        "jornadas_estimate": jornadas_estimate,
        "gear_auto": gear_auto,
        "talento_max": {"Talento_Arte/Actores": max_actores, "Talento_Arte/Extras": max_extras},
        "crew_jornadas_base": crew_jornadas
    }

@app.post("/api/calculate")
async def calculate_costs(input_data: CalculationInput):
    """Endpoint principal de cálculo de costos"""
    subtotal_produccion = 0.0
    
    # Calcular costo directo por cada ítem
    costos_items = []
    for item in input_data.items:
        categoria = item.categoria
        item_name = item.item
        
        if categoria not in RATE_CARD:
            continue
            
        if item_name not in RATE_CARD[categoria]:
            continue
            
        rates = RATE_CARD[categoria][item_name]
        
        if "racion" in rates:  # Catering especial
            costo = item.personas * item.jornadas * rates["racion"]
        else:
            costo = item.cantidad * item.jornadas * rates["unitario"]
        
        subtotal_produccion += costo
        costos_items.append({
            "categoria": categoria,
            "item": item_name,
            "cantidad": item.cantidad,
            "jornadas": item.jornadas,
            "personas": getattr(item, 'personas', 1.0),
            "unitario": rates.get("racion", rates["unitario"]),
            "costo": costo
        })
    
    # Capa comercial
    overhead = subtotal_produccion * (input_data.overhead_pct / 100)
    imprevistos = subtotal_produccion * (input_data.imprevistos_pct / 100)
    subtotal_con_gastos = subtotal_produccion + overhead + imprevistos
    fee_productora = subtotal_con_gastos * (input_data.fee_pct / 100)
    neto_total = subtotal_con_gastos + fee_productora
    
    iva = neto_total * 0.19 if input_data.iva_enabled else 0.0
    total_licitacion = neto_total + iva
    
    result = {
        "costos_items": costos_items,
        "subtotal_produccion": subtotal_produccion,
        "overhead": overhead,
        "imprevistos": imprevistos,
        "fee_productora": fee_productora,
        "neto_total": neto_total,
        "iva": iva,
        "total_licitacion": total_licitacion,
        "overhead_pct": input_data.overhead_pct,
        "imprevistos_pct": input_data.imprevistos_pct,
        "fee_pct": input_data.fee_pct,
        "iva_enabled": input_data.iva_enabled
    }
    
    return result

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, reload=True)
