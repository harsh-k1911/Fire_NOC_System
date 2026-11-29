"""
A small JSON API, for systems rather than people.

The rest of this project answers a browser: a view renders a template and a
person reads it. That is the right shape for an applicant filling in a form or
an administrator working through a queue, but it is the wrong shape for
another system. A bank asked to accept a Fire NOC, an insurer pricing a
policy, or a municipal portal cross-checking its own records all want to ask
one question and get one answer — not to parse a page of HTML that changes
whenever the layout does.

So the endpoints here return JSON, are versioned, and keep a single error
shape across every failure. There is no REST framework behind them: Django
already routes, authenticates and serialises, and the whole surface is small
enough that hand-written views are clearer than a dependency every teammate
would have to install.

Everything a certificate check needs already exists in `verification.py`; this
module is a transport in front of it, not a second implementation.
"""

import logging
import time

from django.core.cache import cache
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from . import queries, verification
from .models import NOC
from .views import is_admin

logger = logging.getLogger(__name__)

API_VERSION = 'v1'

# The public verification endpoint is the one an unauthenticated stranger can
# reach, so it is the one worth limiting. Generous enough that a real
# integration checking certificates in bulk is unaffected, tight enough that a
# script walking the number series gets nowhere.
PUBLIC_RATE_LIMIT = 30          # requests
PUBLIC_RATE_WINDOW = 60         # seconds

# A client may ask for a larger page than this; it will not get one.
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

# Sorting is allow-listed rather than passed through, so a query parameter can
# never name an arbitrary column.
SORTABLE_FIELDS = {
    'issued_at': 'issued_at',
    'valid_until': 'valid_until',
    'noc_number': 'noc_number',
    'status': 'status',
}


# --------------------------------------------------------------------- errors

class ApiError(Exception):
    """
    An error the client is allowed to see.

    Anything raised as one of these is reported verbatim. Anything else that
    escapes a handler is reported as a generic 500, because an unexpected
    exception's message may name a table, a column or a file path.
    """

    status = 500
    code = 'server_error'

    def __init__(self, message, *, details=None, status=None, code=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if status is not None:
            self.status = status
        if code is not None:
            self.code = code


class BadRequest(ApiError):
    status, code = 400, 'bad_request'


class Unauthorized(ApiError):
    status, code = 401, 'unauthorized'


class Forbidden(ApiError):
    status, code = 403, 'forbidden'


class NotFound(ApiError):
    status, code = 404, 'not_found'


class MethodNotAllowed(ApiError):
    status, code = 405, 'method_not_allowed'


class RateLimited(ApiError):
    status, code = 429, 'rate_limited'


def error_response(error, request_id=None):
    """
    Every failure in this API leaves through here.

    One shape for every error, so a client can write one branch to handle them
    instead of guessing per endpoint. The HTTP status carries the category and
    the body carries the detail; neither is ever a stack trace.
    """
    payload = {
        'error': {
            'status': error.status,
            'code': error.code,
            'message': error.message,
        }
    }
    if error.details:
        payload['error']['details'] = error.details
    if request_id:
        payload['error']['request_id'] = request_id

    response = JsonResponse(payload, status=error.status)
    if isinstance(error, RateLimited):
        response['Retry-After'] = str(error.details.get('retry_after', PUBLIC_RATE_WINDOW))
    if isinstance(error, MethodNotAllowed):
        response['Allow'] = ', '.join(error.details.get('allowed', ['GET']))
    return response


# ---------------------------------------------------------------- rate limit

def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip() or 'unknown'
    return request.META.get('REMOTE_ADDR') or 'unknown'


def _enforce_rate_limit(request, *, limit, window, bucket):
    """
    A fixed-window counter per client address, held in the cache.

    Deliberately simple. A fixed window lets a client send up to twice the
    limit across a window boundary, which a sliding window would not — but the
    purpose here is to stop a script enumerating certificates, not to meter
    billing, and the simpler thing is the thing that is obviously correct.

    In this project the cache is per-process memory, so the limit applies per
    worker. A deployment running several workers would point CACHES at Redis
    to make it global; nothing in this function changes.
    """
    key = f'api:{bucket}:{_client_ip(request)}'

    # add() only sets the key if it is absent, which starts the window without
    # a read-then-write race between two simultaneous requests.
    cache.add(key, 0, window)
    try:
        used = cache.incr(key)
    except ValueError:
        # The window expired between add() and incr().
        cache.set(key, 1, window)
        used = 1

    if used > limit:
        raise RateLimited(
            f'Too many requests. This endpoint allows {limit} requests per '
            f'{window} seconds.',
            details={'limit': limit, 'window_seconds': window,
                     'retry_after': window})


# ------------------------------------------------------------------ plumbing

def api_endpoint(*, methods=('GET',), require_admin=False,
                 rate_limit=None, bucket=''):
    """
    Wraps a handler with everything every endpoint needs, in a fixed order.

    The order matters and is the same for all of them: method check, then rate
    limit, then authentication, then authorisation, then the handler. Rate
    limiting sits before authentication on purpose — an unauthenticated
    attacker must not be able to spend our time proving they are
    unauthenticated.
    """
    def decorator(handler):
        def wrapped(request, *args, **kwargs):
            started = time.monotonic()
            try:
                if request.method not in methods:
                    raise MethodNotAllowed(
                        f'{request.method} is not allowed on this endpoint.',
                        details={'allowed': list(methods)})

                if rate_limit:
                    _enforce_rate_limit(
                        request, limit=rate_limit[0], window=rate_limit[1],
                        bucket=bucket or handler.__name__)

                if require_admin:
                    if not request.user.is_authenticated:
                        raise Unauthorized(
                            'This endpoint requires an authenticated '
                            'departmental administrator.')
                    if not is_admin(request.user):
                        raise Forbidden(
                            'This endpoint is restricted to departmental '
                            'administrators.')

                payload = handler(request, *args, **kwargs)
                response = JsonResponse(payload, status=200)

            except ApiError as error:
                response = error_response(error)
            except Exception:
                # Logged in full for us, described in one flat sentence for
                # them. An exception message can name a table, a column or a
                # file path, and none of that belongs in a public response.
                logger.exception('Unhandled error in %s', handler.__name__)
                response = error_response(ApiError(
                    'The server could not complete this request.'))

            response['X-API-Version'] = API_VERSION
            response['X-Response-Time-ms'] = f'{(time.monotonic() - started) * 1000:.1f}'
            return response

        wrapped.__name__ = handler.__name__
        wrapped.__doc__ = handler.__doc__
        return wrapped
    return decorator


def _int_param(request, name, default, *, minimum=None, maximum=None):
    """Read an integer query parameter, or explain why it was not one."""
    raw = request.GET.get(name)
    if raw in (None, ''):
        return default
    try:
        value = int(raw)
    except ValueError:
        raise BadRequest(f"'{name}' must be a whole number.",
                         details={'parameter': name, 'received': raw})
    if minimum is not None and value < minimum:
        raise BadRequest(f"'{name}' must be {minimum} or greater.",
                         details={'parameter': name, 'received': value})
    # A value above the maximum is capped rather than refused: asking for a
    # thousand rows is not a mistake worth failing, it is just more than this
    # endpoint will give.
    if maximum is not None and value > maximum:
        return maximum
    return value


# ----------------------------------------------------------- serialisation

def certificate_json(noc, *, include_application=True):
    """
    One certificate as the API presents it.

    Kept in one place so the single-certificate and list endpoints cannot
    drift apart, and so adding a field is a one-line change rather than a hunt.
    """
    payload = {
        'certificate_number': noc.noc_number,
        'status': noc.status,
        'issued_at': noc.issued_at.isoformat(),
        'valid_from': noc.valid_from.isoformat(),
        'valid_until': noc.valid_until.isoformat(),
        'is_currently_valid': noc.is_currently_valid,
        'issued_by': noc.issued_by_label or None,
    }
    if include_application:
        application = noc.application
        payload['application'] = {
            'application_number': application.application_id,
            'applicant_name': application.full_name,
            'building_name': application.building_name,
            'address': application.building_address,
            'city': application.city,
            'pin_code': application.pin_code,
            'occupancy_type': application.occupancy_type,
        }
    return payload


# ------------------------------------------------------------------ endpoints

@csrf_exempt
@api_endpoint(methods=('GET',),
              rate_limit=(PUBLIC_RATE_LIMIT, PUBLIC_RATE_WINDOW),
              bucket='verify')
def certificate_detail(request, number):
    """
    GET /api/v1/certificates/<number>/?code=<verification code>

    The machine-readable form of the public verification page. Open to anyone,
    because a certificate nobody can check is not worth issuing — but the
    printed code is required as well as the number, so the series cannot be
    walked to harvest applicant names and addresses.

    A wrong code and an unknown number both answer 404, for the same reason:
    distinguishing them would turn this endpoint into a way to discover which
    certificate numbers exist.
    """
    code = request.GET.get('code', '').strip()
    if not code:
        raise BadRequest(
            "A verification code is required. It is printed on the "
            "certificate beneath the QR code.",
            details={'parameter': 'code'})

    result = verification.check(number, code)

    if result.noc is None:
        raise NotFound(
            'No certificate matches that number and verification code.',
            details={'certificate_number': verification.normalise_number(number)})

    return {
        'data': certificate_json(result.noc),
        'verification': {
            'outcome': result.outcome,
            'genuine': result.outcome != verification.ALTERED,
            'usable_today': result.is_valid,
            'explanation': _OUTCOME_TEXT[result.outcome],
        },
    }


_OUTCOME_TEXT = {
    verification.VALID: 'This certificate is on record, has not been '
                        'withdrawn, and its details match what was recorded '
                        'when it was issued.',
    verification.EXPIRED: 'This certificate is genuine, but its validity '
                          'period has ended.',
    verification.REVOKED: 'This certificate was issued and has since been '
                          'revoked by the department.',
    verification.ALTERED: 'A certificate with this number exists, but its '
                          'record no longer matches the digest taken when it '
                          'was issued. Do not rely on it.',
    verification.UNKNOWN: 'No certificate matches those details.',
}


@api_endpoint(methods=('GET',), require_admin=True)
def certificate_list(request):
    """
    GET /api/v1/certificates/?status=&q=&sort=&page=&per_page=

    The department's own view of what it has issued. Restricted to
    administrators: unlike a single lookup, a list is exactly the bulk
    disclosure the public endpoint is designed to prevent.
    """
    status = request.GET.get('status', '').strip().upper()
    if status and status not in dict(NOC.STATUS_CHOICES):
        raise BadRequest(
            f"'{status}' is not a certificate status.",
            details={'parameter': 'status',
                     'allowed': [value for value, _ in NOC.STATUS_CHOICES]})

    sort = request.GET.get('sort', '-issued_at').strip()
    descending = sort.startswith('-')
    field = sort.lstrip('-')
    if field not in SORTABLE_FIELDS:
        raise BadRequest(
            f"'{sort}' is not a sortable field.",
            details={'parameter': 'sort',
                     'allowed': sorted(SORTABLE_FIELDS)})
    order_by = ('-' if descending else '') + SORTABLE_FIELDS[field]

    page_number = _int_param(request, 'page', 1, minimum=1)
    per_page = _int_param(request, 'per_page', DEFAULT_PAGE_SIZE,
                          minimum=1, maximum=MAX_PAGE_SIZE)

    # select_related is what keeps this to two queries regardless of page
    # size: without it, reading application details inside the loop below
    # would issue one query per certificate.
    certificates = (queries.issued_certificates(
        search=request.GET.get('q', '').strip(), status=status)
        .order_by(order_by, '-pk'))

    paginator = Paginator(certificates, per_page)
    try:
        page = paginator.page(page_number)
    except PageNotAnInteger:
        raise BadRequest("'page' must be a whole number.",
                         details={'parameter': 'page'})
    except EmptyPage:
        # An out-of-range page is an empty result, not an error: a client
        # walking pages until it runs out should not have to treat the last
        # step as a failure.
        return {
            'data': [],
            'meta': _meta(paginator, page_number, per_page, sort, status,
                          request, empty=True),
        }

    return {
        'data': [certificate_json(noc) for noc in page.object_list],
        'meta': _meta(paginator, page.number, per_page, sort, status, request),
    }


def _meta(paginator, page_number, per_page, sort, status, request, empty=False):
    """
    What the client needs to page through the collection.

    `per_page` is echoed back because the request may have asked for more than
    MAX_PAGE_SIZE and quietly received less; a client that does not know that
    would conclude the collection had ended early.
    """
    return {
        'page': page_number,
        'per_page': per_page,
        'max_per_page': MAX_PAGE_SIZE,
        'total': paginator.count,
        'pages': paginator.num_pages,
        'has_next': (not empty) and page_number < paginator.num_pages,
        'sort': sort,
        'filters': {'status': status or None,
                    'q': request.GET.get('q', '').strip() or None},
    }


@csrf_exempt
def unknown_endpoint(request, path=''):
    """
    Anything under /api/ that is not a route.

    Without this, a mistyped URL would fall through to Django's HTML 404 page
    and a client expecting JSON would receive a page of markup. One API, one
    content type, including when the client is wrong.
    """
    response = error_response(NotFound(
        f"No API endpoint at '/{path}'.",
        details={'documentation': '/api/v1/'}))
    response['X-API-Version'] = API_VERSION
    return response


@api_endpoint(methods=('GET',))
def index(request):
    """GET /api/v1/ — what this API offers."""
    return {
        'service': 'FireNOC Management System API',
        'version': API_VERSION,
        'endpoints': [
            {
                'method': 'GET',
                'path': '/api/v1/certificates/{number}/?code={code}',
                'description': 'Verify one certificate. Public; rate limited.',
                'authentication': 'none',
            },
            {
                'method': 'GET',
                'path': '/api/v1/certificates/',
                'description': 'List issued certificates, with filtering, '
                               'sorting and pagination.',
                'authentication': 'administrator session',
            },
        ],
        'rate_limit': {'requests': PUBLIC_RATE_LIMIT,
                       'window_seconds': PUBLIC_RATE_WINDOW,
                       'applies_to': 'the public verification endpoint'},
        'error_format': {
            'error': {'status': 'int', 'code': 'string', 'message': 'string',
                      'details': 'object, optional'},
        },
    }
