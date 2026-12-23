import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    production = (
        os.getenv("GRADIENT_ENV", os.getenv("FLASK_ENV", "development"))
        .lower() == "production"
    )

    debug = os.getenv("FLASK_DEBUG") == "1" and not production

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=debug
    )
