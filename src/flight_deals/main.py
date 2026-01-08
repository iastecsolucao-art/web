import argparse
import json
import logging
import os
from dataclasses import dataclass
from datetime import date, timedelta
from email.message import EmailMessage
import smtplib
import ssl
from typing import Any, Dict, List

import requests


@dataclass
class SearchConfig:
    origin: str
    destination: str
    days_ahead: int
    nights_min: int
    nights_max: int
    currency: str
    max_price: float | None
    output_path: str | None
    direct_flights_only: bool
    email_enabled: bool
    email_to: List[str]
    email_from: str
    email_subject: str
    smtp_host: str
    smtp_port: int
    smtp_user: str | None
    smtp_password: str | None


@dataclass
class Deal:
    price: float
    currency: str
    departure: str
    arrival: str
    route: str
    deep_link: str


def parse_config(raw: Dict[str, Any]) -> SearchConfig:
    return SearchConfig(
        origin=raw.get("origin", "SAO"),
        destination=raw.get("destination", "FOR"),
        days_ahead=int(raw.get("days_ahead", 30)),
        nights_min=int(raw.get("nights_min", 3)),
        nights_max=int(raw.get("nights_max", 7)),
        currency=raw.get("currency", "BRL"),
        max_price=float(raw["max_price"]) if raw.get("max_price") is not None else None,
        output_path=raw.get("output_path"),
        direct_flights_only=bool(raw.get("direct_flights_only", True)),
        email_enabled=bool(raw.get("email", {}).get("enabled", False)),
        email_to=list(raw.get("email", {}).get("to", [])),
        email_from=raw.get("email", {}).get("from", ""),
        email_subject=raw.get("email", {}).get(
            "subject", "Ofertas de passagens SP -> Fortaleza"
        ),
        smtp_host=raw.get("smtp", {}).get("host", ""),
        smtp_port=int(raw.get("smtp", {}).get("port", 587)),
        smtp_user=raw.get("smtp", {}).get("user"),
        smtp_password=raw.get("smtp", {}).get("password"),
    )


def load_config(path: str) -> SearchConfig:
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Arquivo de configuracao nao encontrado: {path}. "
            "Copie config.example.json para config.json e ajuste os valores."
        )
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    return parse_config(data)


def build_search_params(config: SearchConfig) -> Dict[str, Any]:
    today = date.today()
    date_from = today.strftime("%d/%m/%Y")
    date_to = (today + timedelta(days=config.days_ahead)).strftime("%d/%m/%Y")

    params: Dict[str, Any] = {
        "fly_from": config.origin,
        "fly_to": config.destination,
        "date_from": date_from,
        "date_to": date_to,
        "nights_in_dst_from": config.nights_min,
        "nights_in_dst_to": config.nights_max,
        "curr": config.currency,
        "limit": 10,
        "sort": "price",
    }

    if config.direct_flights_only:
        params["max_stopovers"] = 0

    return params


def fetch_deals(config: SearchConfig, api_key: str) -> List[Deal]:
    url = "https://api.tequila.kiwi.com/v2/search"
    params = build_search_params(config)
    response = requests.get(url, headers={"apikey": api_key}, params=params, timeout=30)
    response.raise_for_status()
    payload = response.json()

    deals: List[Deal] = []
    for item in payload.get("data", []):
        price = float(item.get("price", 0))
        route = " -> ".join(leg["cityTo"] for leg in item.get("route", []))
        deals.append(
            Deal(
                price=price,
                currency=config.currency,
                departure=item.get("local_departure", ""),
                arrival=item.get("local_arrival", ""),
                route=route,
                deep_link=item.get("deep_link", ""),
            )
        )

    return deals


def filter_deals(deals: List[Deal], max_price: float | None) -> List[Deal]:
    if max_price is None:
        return deals
    return [deal for deal in deals if deal.price <= max_price]


def save_results(deals: List[Deal], path: str) -> None:
    payload = [deal.__dict__ for deal in deals]
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


def format_deal(deal: Deal) -> str:
    return (
        f"Rota: {deal.route}\n"
        f"Partida: {deal.departure}\n"
        f"Chegada: {deal.arrival}\n"
        f"Preco: {deal.currency} {deal.price:.2f}\n"
        f"Link: {deal.deep_link}\n"
    )


def build_email_body(config: SearchConfig, deals: List[Deal]) -> str:
    header = (
        f"Busca diaria de passagens {config.origin} -> {config.destination}\n"
        f"Periodo: {config.days_ahead} dias, {config.nights_min}-{config.nights_max} noites\n\n"
    )
    if not deals:
        return header + "Nenhuma oferta encontrada com os criterios informados.\n"
    return header + "\n".join(format_deal(deal) for deal in deals)


def send_email(config: SearchConfig, body: str) -> None:
    if not config.email_from or not config.email_to:
        raise ValueError("Parametros de email incompletos (from/to).")
    if not config.smtp_host:
        raise ValueError("Parametro smtp.host nao informado.")

    message = EmailMessage()
    message["From"] = config.email_from
    message["To"] = ", ".join(config.email_to)
    message["Subject"] = config.email_subject
    message.set_content(body)

    context = ssl.create_default_context()
    with smtplib.SMTP(config.smtp_host, config.smtp_port) as client:
        client.starttls(context=context)
        if config.smtp_user and config.smtp_password:
            client.login(config.smtp_user, config.smtp_password)
        client.send_message(message)


def run(config_path: str) -> int:
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

    api_key = os.environ.get("TEQUILA_API_KEY")
    if not api_key:
        logging.error("Defina a variavel de ambiente TEQUILA_API_KEY.")
        return 1

    try:
        config = load_config(config_path)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        logging.error(str(exc))
        return 1

    try:
        deals = fetch_deals(config, api_key)
    except requests.RequestException as exc:
        logging.error("Erro ao consultar API: %s", exc)
        return 1

    filtered = filter_deals(deals, config.max_price)

    if filtered:
        logging.info("Foram encontradas %d ofertas.", len(filtered))
        for deal in filtered:
            print(format_deal(deal))
    else:
        logging.info("Nenhuma oferta encontrada com os criterios informados.")

    if config.output_path:
        save_results(filtered, config.output_path)
        logging.info("Resultados salvos em %s", config.output_path)

    if config.email_enabled:
        try:
            body = build_email_body(config, filtered)
            send_email(config, body)
            logging.info("Email enviado para %s", ", ".join(config.email_to))
        except (ValueError, smtplib.SMTPException) as exc:
            logging.error("Falha ao enviar email: %s", exc)
            return 1

    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Busca diaria de passagens com desconto (SP -> Fortaleza)."
    )
    parser.add_argument(
        "--config",
        default="config.json",
        help="Caminho para o arquivo de configuracao JSON.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    raise SystemExit(run(args.config))
