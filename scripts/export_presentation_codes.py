"""Export the complete response presentation vocabulary without credentials."""
import json
from operator_api.presentation import Code

if __name__ == "__main__":
    print(json.dumps([code.value for code in Code]))
