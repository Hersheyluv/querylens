"""WSGI entry point: `flask --app app.wsgi run` or a production WSGI server."""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
