from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import engine
from .conjugates import Role
from .errors import ApiError
from .units import PhysicalUnits, ReducedUnits

app = FastAPI(title="ZtoT compute")

RESERVED = {"e", "pi", "T", "beta"}


class TemperatureRange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min: float
    max: float
    points: int = Field(ge=2, le=1000)


class ParseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    partition_function: str = Field(min_length=1)
    temperature_variable: Literal["T", "beta"]
    parameters: dict[str, float | None] = Field(default_factory=dict)

    @field_validator("parameters")
    @classmethod
    def _names(cls, value: dict) -> dict:
        import re

        for name in value:
            if name in RESERVED or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", name):
                raise ValueError(f"쓸 수 없는 파라미터 이름 {name}")
        return value


class DerivationRequest(ParseRequest):
    temperature: float
    temperature_range: TemperatureRange | None = None
    parameter_roles: dict[str, Role] = Field(default_factory=dict)
    units: PhysicalUnits | ReducedUnits | None = Field(default=None, discriminator="mode")

    @field_validator("parameter_roles")
    @classmethod
    def _role_names(cls, value: dict) -> dict:
        return cls._names(value)

    @field_validator("temperature_range")
    @classmethod
    def _range(cls, value: TemperatureRange | None) -> TemperatureRange | None:
        if value is not None and value.max <= value.min:
            raise ValueError("max는 min보다 커야 합니다")
        return value


@app.exception_handler(ApiError)
async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(exc.body(), status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {
            "position": None,
            "reason": f"{'.'.join(str(p) for p in err['loc'][1:])}: {err['msg']}",
        }
        for err in exc.errors()
    ]
    body = ApiError("invalid-request", "요청 형식이 올바르지 않습니다.", details).body()
    return JSONResponse(body, status_code=400)


@app.exception_handler(Exception)
async def _internal(_: Request, exc: Exception) -> JSONResponse:
    body = ApiError("internal-error", "서버 내부 오류가 발생했습니다.", status=500).body()
    return JSONResponse(body, status_code=500)


@app.get("/health")
@app.get("/internal/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/internal/v1/partition-functions/parse")
def parse(req: ParseRequest) -> dict:
    parsed = engine.parse(req.partition_function, req.temperature_variable, req.parameters)
    return {**parsed["parse"], "warnings": []}


@app.post("/internal/v1/derivations")
def derivations(req: DerivationRequest, include_conjugates: bool = True) -> dict:
    rng = req.temperature_range.model_dump() if req.temperature_range else None
    return engine.derive(
        req.partition_function,
        req.temperature_variable,
        req.parameters,
        req.temperature,
        rng,
        req.parameter_roles,
        include_conjugates=include_conjugates,
        physical=req.units if isinstance(req.units, PhysicalUnits) else None,
    )
