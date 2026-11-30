"""Download everything the model needs: python -m loadline.fetch"""
from . import eia, weather


def main():
    eia.download()
    weather.download()


if __name__ == "__main__":
    main()
