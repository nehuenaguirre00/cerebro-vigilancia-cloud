from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class Hallazgo(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:str
    titulo:str
    area:str
    severidad:Literal['CRITICAL','HIGH','MEDIUM','LOW','INFO']
    clasificacion:Literal['CONFIRMED_ERROR','POTENTIAL_RISK','HYPOTHESIS','IMPROVEMENT']
    confianza:float=Field(ge=0,le=1)
    archivos:list[str]
    evidencia:list[str]
    descripcion:str
    impacto:str
    recomendacion:str
    validacion:list[str]

class LoteHallazgos(BaseModel):
    model_config=ConfigDict(extra='forbid')
    hallazgos:list[Hallazgo]
    resumen_lote:str

class Sintesis(BaseModel):
    model_config=ConfigDict(extra='forbid')
    estado:Literal['HEALTHY','DEGRADED','CRITICAL','INCONCLUSIVE']
    resumen:str
    areas_cubiertas:list[str]
    areas_no_verificadas:list[str]
    prioridades:list[str]
