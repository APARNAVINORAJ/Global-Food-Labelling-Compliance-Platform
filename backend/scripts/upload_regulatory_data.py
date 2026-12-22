import mimetypes
from pathlib import Path

import boto3

from app.core.config import (
    get_aws_region,
    get_regulatory_s3_bucket,
    get_regulatory_s3_prefix,
)


BASE_DIRECTORY = Path("regulatory_data")


def upload_file(s3_client, file_path: Path, country_folder: str):
    relative_path = file_path.relative_to(
        BASE_DIRECTORY / country_folder
    )

    s3_key = (
        f"{get_regulatory_s3_prefix()}/"
        f"{country_folder}/"
        f"{relative_path.as_posix()}"
    )

    content_type, _ = mimetypes.guess_type(file_path.name)

    extra_args = {}

    if content_type:
        extra_args["ContentType"] = content_type

    print(
        f"Uploading {file_path} -> "
        f"s3://{get_regulatory_s3_bucket()}/{s3_key}"
    )

    if extra_args:
        s3_client.upload_file(
            str(file_path),
            get_regulatory_s3_bucket(),
            s3_key,
            ExtraArgs=extra_args,
        )
    else:
        s3_client.upload_file(
            str(file_path),
            get_regulatory_s3_bucket(),
            s3_key,
        )


def upload_country(country_folder: str):
    directory = BASE_DIRECTORY / country_folder

    if not directory.exists():
        print(f"Directory does not exist: {directory}")
        return

    if not get_regulatory_s3_bucket():
        print("REGULATORY_S3_BUCKET is not configured.")
        return

    s3_client = boto3.client(
        "s3",
        region_name=get_aws_region(),
    )

    files = [
        file
        for file in directory.rglob("*")
        if file.is_file() and file.name != ".gitkeep"
    ]

    if not files:
        print(f"No regulatory files found for {country_folder}.")
        return

    for file_path in files:
        upload_file(
            s3_client,
            file_path,
            country_folder,
        )

    print(f"Uploaded {len(files)} files for {country_folder}.")


if __name__ == "__main__":
    upload_country("australia")