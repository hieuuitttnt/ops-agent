from pydantic import ValidationError


def describe_validation_error(error: ValidationError) -> str:
    """Say which fields are wrong and why, for example "severity: Field required"."""
    problems = []
    for item in error.errors():
        path_parts = []
        for part in item["loc"]:
            path_parts.append(str(part))
        field_name = ".".join(path_parts)

        if field_name == "":
            # The whole value is wrong, not one field of it.
            problems.append(item["msg"])
        else:
            problems.append(f"{field_name}: {item['msg']}")
    return "; ".join(problems)
