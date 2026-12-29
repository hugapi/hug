import idna
import typer


def domain(name: str):
    try:
        print(idna.encode(name).decode("ascii"))
    except idna.IDNAError:
        raise typer.BadParameter("Invalid domain label.") from None


if __name__ == "__main__":
    typer.run(domain)
