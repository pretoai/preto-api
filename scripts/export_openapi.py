"""Export OpenAPI specification (Gap #17)."""

import json
import sys
from pathlib import Path


def export_openapi_spec():
    """
    Export FastAPI OpenAPI spec to static file for preto-docs (Gap #17).

    Exports to static/openapi.yaml for documentation site.
    """
    # Add parent directory to path
    sys.path.insert(0, str(Path(__file__).parent.parent))

    from app.main import create_app

    # Create app instance
    app = create_app()

    # Get OpenAPI schema
    openapi_schema = app.openapi()

    # Create static directory if it doesn't exist
    static_dir = Path(__file__).parent.parent / "static"
    static_dir.mkdir(exist_ok=True)

    # Export as JSON
    json_path = static_dir / "openapi.json"
    with open(json_path, "w") as f:
        json.dump(openapi_schema, f, indent=2)
    print(f"✓ Exported OpenAPI spec to {json_path}")

    # Export as YAML
    try:
        import yaml

        yaml_path = static_dir / "openapi.yaml"
        with open(yaml_path, "w") as f:
            yaml.dump(openapi_schema, f, default_flow_style=False, sort_keys=False)
        print(f"✓ Exported OpenAPI spec to {yaml_path}")
    except ImportError:
        print("⚠ PyYAML not installed, skipping YAML export")

    print(f"\n📋 OpenAPI Spec Summary:")
    print(f"  Title: {openapi_schema['info']['title']}")
    print(f"  Version: {openapi_schema['info']['version']}")
    print(f"  Endpoints: {len(openapi_schema['paths'])}")
    print(f"  Schemas: {len(openapi_schema['components']['schemas'])}")


if __name__ == "__main__":
    export_openapi_spec()
