class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message


def missing():
    return ApiError(404, "NOT_FOUND", "대상을 찾을 수 없습니다.")


def conflict(code="VERSION_CONFLICT", message="현재 상태를 다시 확인하세요."):
    return ApiError(409, code, message)


def invalid(message):
    return ApiError(422, "INVALID_INPUT", message)
