import json
import logging

from config import DATA_DIR
from workflow.graph import build_workflow

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)


def test():
    workflow = build_workflow()

    with open(f"{DATA_DIR}/test_cases.json") as f:
        test_cases = json.load(f)

    for test_case in test_cases:
        property_type = test_case["property_type"]
        address = test_case["address"]
        logger.info(
            "Test started: property_type='%s', address='%s'", property_type, address
        )
        state = workflow.invoke({"property_type": property_type, "address": address})
        output_path = state["output_path"]
        logger.info("Test completed: report saved at %s", output_path)


if __name__ == "__main__":
    test()
