import sys
from pathlib import Path

from .jobs import get_job, run
from .service import Service


def main(argv=None):
    directory, job_id = sys.argv[1:] if argv is None else argv
    service = Service(directory)
    service.output = Path(get_job(service, job_id)["output"]).parent
    run(service, job_id)


if __name__ == "__main__":
    main()
