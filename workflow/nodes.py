import json
import logging
from uuid import uuid4

import pandas as pd
import requests
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from markdown_pdf import MarkdownPdf, Section

from config import (
    ARCGIS_ENRICH_URL,
    ARCGIS_PASSWORD,
    ARCGIS_URL,
    ARCGIS_USERNAME,
    MAX_RADIUS,
    OPENAI_MODEL,
    OUTPUT_DIR,
    RENTCAST_API_KEY,
    RENTCAST_URL,
)
from workflow.prompts import (
    DRAFT_REPORT_GENERATOR_PROMPT,
    FINAL_REPORT_GENERATOR_PROMPT,
)
from workflow.state import AnalyzerState, State
from workflow.tools import data_analyzer

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


def subject_property_collector(state: State):
    """Collects subject property details from RentCast."""
    logger.info("[subject_property_collector] Starting subject property collection")
    address = state["address"]
    id = address.replace(" ", "-")
    url = f"{RENTCAST_URL}/properties/{id}"
    headers = {"X-Api-Key": RENTCAST_API_KEY}
    response = requests.get(url, headers=headers)
    response.raise_for_status()
    subject_property = response.json()
    logger.info("[subject_property_collector] Completed subject property collection")
    return {"subject_property": [subject_property]}


def sale_listings_collector(state: State):
    """Collects nearby sale listings from RentCast."""
    logger.info("[sale_listings_collector] Starting sale listings collection")
    property_type = state["property_type"]
    address = state["address"]
    url = f"{RENTCAST_URL}/listings/sale"
    headers = {"X-Api-Key": RENTCAST_API_KEY}
    params = {
        "address": address,
        "radius": MAX_RADIUS,
        "propertyType": property_type,
        "limit": 500,
        "offset": 0,
    }
    sale_listings = []
    while True:
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        data = response.json()
        sale_listings.extend(data)
        if len(data) < params["limit"]:
            break
        else:
            params["offset"] += 500
    logger.info("[sale_listings_collector] Completed sale listings collection")
    return {"sale_listings": sale_listings}


def rental_listings_collector(state: State):
    """Collects nearby rental listings from RentCast."""
    logger.info("[rental_listings_collector] Starting rental listings collection")
    property_type = state["property_type"]
    address = state["address"]
    url = f"{RENTCAST_URL}/listings/rental/long-term"
    headers = {"X-Api-Key": RENTCAST_API_KEY}
    params = {
        "address": address,
        "radius": MAX_RADIUS,
        "propertyType": property_type,
        "limit": 500,
        "offset": 0,
    }
    rental_listings = []
    while True:
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        data = response.json()
        rental_listings.extend(data)
        if len(data) < params["limit"]:
            break
        else:
            params["offset"] += 500
    logger.info("[rental_listings_collector] Completed rental listings collection")
    return {"rental_listings": rental_listings}


def demographic_stats_collector(state: State):
    """Collects nearby demographic statistics from ArcGIS."""
    logger.info(
        "[demographic_stats_collector] Starting demographic statistics collection"
    )
    address = state["address"]
    params = {
        "username": ARCGIS_USERNAME,
        "password": ARCGIS_PASSWORD,
        "referer": ARCGIS_URL,
        "f": "json",
    }
    response = requests.post(f"{ARCGIS_URL}/sharing/rest/generateToken", data=params)
    token = response.json().get("token")
    study_areas = [{"address": {"text": address}}]
    variables = [
        "AGEBASE_CY",
        "POPGRW20CY",
        "POPGRWCYFY",
        "TOTHH_CY",
        "HHGRW20CY",
        "HHGRWCYFY",
        "AVGHHSZ_CY",
        "MEDHINC_CY",
        "MHIGRWCYFY",
        "AVGHINC_CY",
        "PCI_CY",
        "MEDDI_CY",
        "MEDVAL_CY",
        "AVGVAL_CY",
        "EMP_CY",
        "UNEMPRT_CY",
        "DPOP_CY",
        "DPOPWRK_CY",
        "TOTHU_CY",
        "VACANT_CY",
        "OWNER_CY",
        "RENTER_CY",
        "EDUCBASECY",
        "BACHDEG_CY",
        "GRADDEG_CY",
    ]
    params = {
        "token": token,
        "studyAreas": json.dumps(study_areas),
        "analysisVariables": ",".join(variables),
        "f": "json",
    }
    response = requests.post(ARCGIS_ENRICH_URL, data=params)
    demographic_stats = response.json()["results"][0]["value"]["FeatureSet"][0][
        "features"
    ][0]["attributes"]
    logger.info(
        "[demographic_stats_collector] Completed demographic statistics collection"
    )
    return {"demographic_stats": [demographic_stats]}


def subject_property_processor(state: State):
    """Processes collected subject property data."""
    logger.info("[subject_property_processor] Starting subject property processing")
    subject_property = pd.json_normalize(state["subject_property"])
    subject_property.rename(
        columns={
            "hoa.fee": "hoaFee",
            "owner.names": "ownerNames",
            "owner.type": "ownerType",
        },
        inplace=True,
    )
    columns = [
        "addressLine1",
        "addressLine2",
        "bedrooms",
        "bathrooms",
        "squareFootage",
        "lotSize",
        "yearBuilt",
        "hoaFee",
        "lastSaleDate",
        "lastSalePrice",
        "ownerNames",
        "ownerType",
    ]
    subject_property = subject_property.reindex(columns=columns)
    logger.info("[subject_property_processor] Completed subject property processing")
    return {"subject_property": subject_property.to_dict(orient="records")}


def sale_listings_processor(state: State):
    """Processes collected sale listings and computes summary statistics."""
    logger.info("[sale_listings_processor] Starting sale listings processing")
    sale_listings = state["sale_listings"]
    sale_listings = pd.json_normalize(sale_listings)
    sale_listings.rename(columns={"hoa.fee": "hoaFee"}, inplace=True)
    sale_listings["pricePerSquareFoot"] = (
        sale_listings["price"] / sale_listings["squareFootage"]
    ).round(2)
    columns = [
        "addressLine1",
        "addressLine2",
        "bedrooms",
        "bathrooms",
        "squareFootage",
        "lotSize",
        "yearBuilt",
        "hoaFee",
        "price",
        "pricePerSquareFoot",
        "listedDate",
        "lastSeenDate",
        "daysOnMarket",
    ]
    sale_listings = sale_listings.reindex(columns=columns)
    sale_listings_stats = pd.DataFrame(
        [
            {
                "averagePrice": sale_listings["price"].mean(),
                "medianPrice": sale_listings["price"].median(),
                "minPrice": sale_listings["price"].min(),
                "maxPrice": sale_listings["price"].max(),
                "averagePricePerSquareFoot": sale_listings["pricePerSquareFoot"].mean(),
                "medianPricePerSquareFoot": sale_listings[
                    "pricePerSquareFoot"
                ].median(),
                "minPricePerSquareFoot": sale_listings["pricePerSquareFoot"].min(),
                "maxPricePerSquareFoot": sale_listings["pricePerSquareFoot"].max(),
                "averageSquareFootage": sale_listings["squareFootage"].mean(),
                "medianSquareFootage": sale_listings["squareFootage"].median(),
                "minSquareFootage": sale_listings["squareFootage"].min(),
                "maxSquareFootage": sale_listings["squareFootage"].max(),
                "averageYearBuilt": sale_listings["yearBuilt"].mean(),
                "medianYearBuilt": sale_listings["yearBuilt"].median(),
                "minYearBuilt": sale_listings["yearBuilt"].min(),
                "maxYearBuilt": sale_listings["yearBuilt"].max(),
                "averageDaysOnMarket": sale_listings["daysOnMarket"].mean(),
                "medianDaysOnMarket": sale_listings["daysOnMarket"].median(),
                "minDaysOnMarket": sale_listings["daysOnMarket"].min(),
                "maxDaysOnMarket": sale_listings["daysOnMarket"].max(),
                "totalListings": len(sale_listings),
            }
        ]
    )
    logger.info("[sale_listings_processor] Completed sale listings processing")
    return {
        "sale_listings": sale_listings.to_dict(orient="records"),
        "sale_listings_stats": sale_listings_stats.to_dict(orient="records"),
    }


def rental_listings_processor(state: State):
    """Processes collected rental listings and computes summary statistics."""
    logger.info("[rental_listings_processor] Starting rental listings processing")
    rental_listings = state["rental_listings"]
    rental_listings = pd.json_normalize(rental_listings)
    rental_listings.rename(columns={"hoa.fee": "hoaFee", "price": "rent"}, inplace=True)
    rental_listings["rentPerSquareFoot"] = (
        rental_listings["rent"] / rental_listings["squareFootage"]
    ).round(2)
    columns = [
        "addressLine1",
        "addressLine2",
        "bedrooms",
        "bathrooms",
        "squareFootage",
        "lotSize",
        "yearBuilt",
        "hoaFee",
        "rent",
        "rentPerSquareFoot",
        "listedDate",
        "lastSeenDate",
        "daysOnMarket",
    ]
    rental_listings = rental_listings.reindex(columns=columns)
    rental_listings_stats = pd.DataFrame(
        [
            {
                "averageRent": rental_listings["rent"].mean(),
                "medianRent": rental_listings["rent"].median(),
                "minRent": rental_listings["rent"].min(),
                "maxRent": rental_listings["rent"].max(),
                "averageRentPerSquareFoot": rental_listings["rentPerSquareFoot"].mean(),
                "medianRentPerSquareFoot": rental_listings[
                    "rentPerSquareFoot"
                ].median(),
                "minRentPerSquareFoot": rental_listings["rentPerSquareFoot"].min(),
                "maxRentPerSquareFoot": rental_listings["rentPerSquareFoot"].max(),
                "averageSquareFootage": rental_listings["squareFootage"].mean(),
                "medianSquareFootage": rental_listings["squareFootage"].median(),
                "minSquareFootage": rental_listings["squareFootage"].min(),
                "maxSquareFootage": rental_listings["squareFootage"].max(),
                "averageYearBuilt": rental_listings["yearBuilt"].mean(),
                "medianYearBuilt": rental_listings["yearBuilt"].median(),
                "minYearBuilt": rental_listings["yearBuilt"].min(),
                "maxYearBuilt": rental_listings["yearBuilt"].max(),
                "averageDaysOnMarket": rental_listings["daysOnMarket"].mean(),
                "medianDaysOnMarket": rental_listings["daysOnMarket"].median(),
                "minDaysOnMarket": rental_listings["daysOnMarket"].min(),
                "maxDaysOnMarket": rental_listings["daysOnMarket"].max(),
                "totalListings": len(rental_listings),
            }
        ]
    )
    logger.info("[rental_listings_processor] Completed rental listings processing")
    return {
        "rental_listings": rental_listings.to_dict(orient="records"),
        "rental_listings_stats": rental_listings_stats.to_dict(orient="records"),
    }


def demographic_stats_processor(state: State):
    """Processes collected demographic statistics."""
    logger.info(
        "[demographic_stats_processor] Starting demographic statistics processing"
    )
    demographic_stats = state["demographic_stats"]
    demographic_stats = pd.DataFrame(demographic_stats)
    columns = [
        "AGEBASE_CY",
        "POPGRW20CY",
        "POPGRWCYFY",
        "TOTHH_CY",
        "HHGRW20CY",
        "HHGRWCYFY",
        "AVGHHSZ_CY",
        "MEDHINC_CY",
        "MHIGRWCYFY",
        "AVGHINC_CY",
        "PCI_CY",
        "MEDDI_CY",
        "MEDVAL_CY",
        "AVGVAL_CY",
        "EMP_CY",
        "UNEMPRT_CY",
        "DPOP_CY",
        "DPOPWRK_CY",
        "TOTHU_CY",
        "VACANT_CY",
        "OWNER_CY",
        "RENTER_CY",
        "EDUCBASECY",
        "BACHDEG_CY",
        "GRADDEG_CY",
    ]
    demographic_stats = demographic_stats.reindex(columns=columns)
    logger.info(
        "[demographic_stats_processor] Completed demographic statistics processing"
    )
    return {"demographic_stats": demographic_stats.to_dict(orient="records")}


def draft_report_generator(state: State):
    """Generates a draft report using collected datasets."""
    logger.info("[draft_report_generator] Starting draft report generation")
    property_type = state["property_type"]
    address = state["address"]
    subject_property = state["subject_property"]
    sale_listings = state["sale_listings"]
    sale_listings_stats = state["sale_listings_stats"]
    rental_listings = state["rental_listings"]
    rental_listings_stats = state["rental_listings_stats"]
    demographic_stats = state["demographic_stats"]
    llm = ChatOpenAI(model=OPENAI_MODEL, reasoning_effort="high")
    agent = create_react_agent(
        model=llm,
        tools=[data_analyzer],
        prompt=DRAFT_REPORT_GENERATOR_PROMPT,
        state_schema=AnalyzerState,
    )
    response = agent.invoke(
        {
            "messages": "\n".join(
                [
                    "Generate a draft report for the following property.",
                    f"Property Type: {property_type}",
                    f"Address: {address}",
                ]
            ),
            "subject_property": subject_property,
            "sale_listings": sale_listings,
            "sale_listings_stats": sale_listings_stats,
            "rental_listings": rental_listings,
            "rental_listings_stats": rental_listings_stats,
            "demographic_stats": demographic_stats,
        },
        config={"recursion_limit": 250},
    )
    draft_report = response["messages"][-1].content
    logger.info("[draft_report_generator] Completed draft report generation")
    return {"draft_report": draft_report}


def final_report_generator(state: State):
    """Generates a final report based on the draft."""
    logger.info("[final_report_generator] Starting final report generation")
    draft_report = state["draft_report"]
    llm = ChatOpenAI(model=OPENAI_MODEL, verbosity="high")
    messages = [
        ("system", f"{FINAL_REPORT_GENERATOR_PROMPT}"),
        (
            "human",
            "\n".join(
                [
                    "Generate a final report based on the following draft.",
                    f"Draft Report:\n{draft_report}",
                ]
            ),
        ),
    ]
    response = llm.invoke(messages)
    final_report = response.content
    logger.info("[final_report_generator] Completed final report generation")
    return {"final_report": final_report}


def pdf_converter(state: State):
    """Converts the final report to a PDF file."""
    logger.info("[pdf_converter] Starting PDF conversion")
    final_report = state["final_report"]
    pdf = MarkdownPdf(toc_level=3, optimize=True)
    pdf.add_section(Section(final_report, toc=False))
    output_path = f"{OUTPUT_DIR}/final_report_{uuid4().hex[:8]}.pdf"
    pdf.save(output_path)
    logger.info("[pdf_converter] Completed PDF conversion")
    return {"output_path": output_path}
