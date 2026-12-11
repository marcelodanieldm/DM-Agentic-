"""Contratos de datos de la verificación de contrapartes (specs/13-latam-verification.spec.md, sección 3)."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.schemas.gateway import BillingInfo
from src.schemas.oracle_latam import OracleLatamResponse

VerifyCountry = Literal["AR", "BR", "MX", "CO"]
IdType = Literal["CUIT_CUIL", "CPF", "CNPJ", "RFC", "NIT", "UNKNOWN"]
Entity = Literal["person", "company"]
TaxIdReason = Literal["bad_length", "bad_characters", "bad_prefix", "bad_date", "repeated_digits", "check_digit_mismatch"]


class TaxIdRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"country": "AR", "tax_id": "33-69345023-9"}]},
    )

    country: VerifyCountry = Field(description="Country: 'AR', 'BR', 'MX' or 'CO'.")
    tax_id: str = Field(min_length=1, max_length=32,
                        description="CUIT/CUIL (AR), CPF or CNPJ (BR), RFC (MX) or NIT with check digit (CO). "
                                    "Dots, dashes, slashes and spaces are ignored.")


class TaxIdChecks(BaseModel):
    format: bool
    check_digit: bool


class TaxIdResult(BaseModel):
    country: VerifyCountry
    tax_id: str
    id_type: IdType
    entity: Entity | None
    valid: bool
    checks: TaxIdChecks
    reason: TaxIdReason | None
    scope_note: str


class TaxIdResponse(TaxIdResult):
    billing: BillingInfo
    request_id: str


def _check_year(value: dt.date | None) -> dt.date | None:
    if value is not None and not 2000 <= value.year <= 2100:
        raise ValueError("date must be between 2000 and 2100")
    return value


class BusinessDayQuery(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"country": "AR", "date": "2026-12-24"}]},
    )

    country: VerifyCountry = Field(default="AR", description="Country: 'AR', 'BR', 'MX' or 'CO'.")
    date: dt.date | None = Field(default=None, description="Date as YYYY-MM-DD (2000 to 2100). Default: today in UTC.")

    _year = field_validator("date")(_check_year)


class BusinessDayResult(BaseModel):
    country: VerifyCountry
    date: dt.date
    business_day: bool
    reason: Literal["weekend", "holiday"] | None
    holiday_name: str | None
    next_business_day: dt.date
    source: str


class BusinessDayResponse(BusinessDayResult):
    billing: BillingInfo
    request_id: str


class CounterpartyRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"country": "BR", "tax_id": "11.222.333/0001-81", "date": "2026-12-24"}]},
    )

    country: VerifyCountry = Field(description="Country: 'AR', 'BR', 'MX' or 'CO'.")
    tax_id: str = Field(min_length=1, max_length=32, description="The counterparty's tax id (see /v1/latam/tax-id).")
    date: dt.date | None = Field(default=None, description="Operation date as YYYY-MM-DD. Default: today in UTC.")

    _year = field_validator("date")(_check_year)


class CounterpartyResponse(BaseModel):
    country: VerifyCountry
    verdict: Literal["OK", "INVALID_TAX_ID"]
    flags: list[Literal["non_business_day", "fx_not_covered", "fx_unavailable"]]
    tax_id: TaxIdResult
    business_day: BusinessDayResult
    fx: OracleLatamResponse | None
    data_hash: str
    billing: BillingInfo
    request_id: str
    checked_at: dt.datetime
