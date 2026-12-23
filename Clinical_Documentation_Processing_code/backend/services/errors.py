"""Service-level errors. The API layer maps them to HTTP status codes."""


class ServiceError(Exception):
    code = "service_error"
    status_code = 500

    def __init__(self, detail):
        super().__init__(str(detail))
        self.detail = detail


class NotFoundError(ServiceError):
    code = "not_found"
    status_code = 404


class InvalidInputError(ServiceError):
    code = "invalid_input"
    status_code = 422


class NoDocumentsError(ServiceError):
    code = "no_documents"
    status_code = 409
