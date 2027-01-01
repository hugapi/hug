"""Reviewed operations for the local stdlib explorer's data-only worker.

Exact paths only. Adding a module, a stub, an overload or a class member
does not grant execution. Each member entry reviews construction of its
receiver as well as that operation. A constructor path by itself grants
no members. Keep module loading import-free for the isolated -I -S worker.

This decision assumes a trusted standard library, checked origins, a fresh
resource-limited process and arguments built solely from JSON and scalar
controls. It grants no access to project code, server or agent interfaces.
"""

# Include transformations of in-memory values, not file-like arguments,
# user callbacks, dynamic lookups or operations on the surrounding environment.
# Even numeric and text libraries may grow unrelated public exports.
_URL_RESULTS = (
    "DefragResult",
    "DefragResultBytes",
    "SplitResult",
    "SplitResultBytes",
    "ParseResult",
    "ParseResultBytes",
)
_EXPORTS = {
    # Fixed codecs only. No registry selection, lookup or handler registration.
    "_codecs": (
        "ascii_decode ascii_encode escape_decode escape_encode latin_1_decode "
        "latin_1_encode raw_unicode_escape_decode raw_unicode_escape_encode "
        "unicode_escape_decode unicode_escape_encode utf_7_decode utf_7_encode "
        "utf_8_decode utf_8_encode utf_16_decode utf_16_encode utf_16_ex_decode "
        "utf_16_be_decode utf_16_be_encode utf_16_le_decode utf_16_le_encode "
        "utf_32_decode utf_32_encode utf_32_ex_decode utf_32_be_decode "
        "utf_32_be_encode utf_32_le_decode utf_32_le_encode"
    ),
    "argparse": "Namespace",
    "array": "array",
    "ast": "literal_eval",
    "asyncio": "iscoroutine iscoroutinefunction",
    # Finite PCM fragments. Leave resampling and stateful ADPCM out.
    "audioop": (
        "add alaw2lin avg avgpp bias byteswap cross findfactor findfit findmax "
        "getsample lin2alaw lin2lin lin2ulaw max maxpp minmax mul reverse rms "
        "tomono tostereo ulaw2lin"
    ),
    "base64": (
        "a85decode a85encode b16decode b16encode b32decode b32encode "
        "b32hexdecode b32hexencode b64decode b64encode b85decode b85encode "
        "decodebytes encodebytes standard_b64decode standard_b64encode "
        "urlsafe_b64decode urlsafe_b64encode"
    ),
    "binascii": (
        "a2b_base64 a2b_hex a2b_qp a2b_uu b2a_base64 b2a_hex b2a_qp b2a_uu "
        "crc32 crc_hqx hexlify unhexlify"
    ),
    "bisect": "bisect bisect_left bisect_right",
    "builtins": (
        "abs all any ascii bin bool bytearray bytes chr complex dict divmod "
        "enumerate filter float format frozenset hex int iter len list map max memoryview min oct ord "
        "pow range repr reversed round set slice sorted str sum tuple zip"
    ),
    "bz2": "compress decompress",
    "calendar": (
        "Calendar HTMLCalendar TextCalendar isleap leapdays weekday monthrange monthcalendar month calendar "
        "firstweekday timegm weekheader"
    ),
    "cgi": "parse_header",
    "cmath": (
        "acos acosh asin asinh atan atanh cos cosh exp isclose isfinite isinf "
        "isnan log log10 phase polar rect sin sinh sqrt tan tanh"
    ),
    "codecs": "encode decode",
    "collections": "Counter deque OrderedDict ChainMap UserDict UserList UserString",
    "colorsys": "hls_to_rgb hsv_to_rgb rgb_to_hls rgb_to_hsv rgb_to_yiq yiq_to_rgb",
    "copy": "copy deepcopy",
    # Parse path spellings only. No lookup, loading or filesystem access.
    "ctypes.macholib.dylib": "dylib_info",
    "ctypes.macholib.framework": "framework_info",
    "csv": "Sniffer DictReader reader list_dialects",
    "curses.ascii": (
        "alt ascii ctrl isalnum isalpha isascii isblank iscntrl isctrl isdigit "
        "isgraph islower ismeta isprint ispunct isspace isupper isxdigit unctrl"
    ),
    "dataclasses": "is_dataclass",
    "datetime": "date datetime time timedelta timezone",
    "decimal": "Decimal DecimalTuple Context",
    "difflib": "Match Differ HtmlDiff SequenceMatcher IS_CHARACTER_JUNK IS_LINE_JUNK get_close_matches ndiff unified_diff context_diff diff_bytes restore",
    "dis": "pretty_flags",
    "doctest": "script_from_examples",
    # Fixed RFC 2047 transforms, never the charset-selecting decoder.
    "email._encoded_words": "decode_q encode_b encode_q len_b len_q",
    # Quoting only. Header parsers may select codecs from the supplied text.
    "email._header_value_parser": "make_quoted_pairs make_parenthesis_pairs quote_string",
    "email._parseaddr": "quote",
    "email.message": "Message",
    "email.parser": "Parser",
    "email": "message_from_bytes message_from_string",
    "email.base64mime": "body_encode decode header_encode header_length",
    "email.charset": "Charset",
    "email.header": "Header decode_header",
    "email.headerregistry": "Address Group",
    "email.quoprimime": (
        "body_encode body_length decode header_decode header_encode "
        "header_length quote unquote"
    ),
    "email.utils": (
        "collapse_rfc2231_value decode_params decode_rfc2231 encode_rfc2231 "
        "format_datetime formataddr getaddresses parseaddr parsedate "
        "parsedate_to_datetime parsedate_tz unquote"
    ),
    "encodings": "normalize_encoding",
    "encodings.base64_codec": "base64_decode base64_encode",
    "encodings.bz2_codec": "bz2_encode",
    "encodings.hex_codec": "hex_decode hex_encode",
    "encodings.idna": "ToASCII ToUnicode nameprep",
    "encodings.punycode": (
        "punycode_decode punycode_encode segregate insertion_unsort generate_integers "
        "selective_len selective_find generate_generalized_integer adapt"
    ),
    "encodings.quopri_codec": "quopri_decode quopri_encode",
    "encodings.utf_7": "decode",
    "encodings.utf_8": "decode",
    "encodings.utf_8_sig": "encode decode",
    "encodings.utf_16": "IncrementalEncoder",
    "encodings.utf_32": "IncrementalEncoder",
    "encodings.utf_16_be": "decode",
    "encodings.utf_16_le": "decode",
    "encodings.utf_32_be": "decode",
    "encodings.utf_32_le": "decode",
    "encodings.uu_codec": "uu_encode uu_decode",
    "encodings.zlib_codec": "zlib_encode",
    "fnmatch": "filter fnmatch fnmatchcase translate",
    "fractions": "Fraction",
    "functools": "reduce",
    "genericpath": "commonprefix",
    "graphlib": "TopologicalSorter",
    "getopt": "getopt",
    "glob": "escape",
    "gzip": "compress decompress",
    "heapq": "merge nlargest nsmallest heappop heappushpop heapreplace",
    "hmac": "compare_digest",
    "html": "escape unescape",
    "imaplib": "Int2AP ParseFlags",
    "importlib.util": "resolve_name",
    "importlib.metadata._itertools": "always_iterable unique_everseen",
    "inspect": "Arguments ArgInfo FullArgSpec cleandoc getblock indentsize isclass isfunction ismethod ismodule isawaitable",
    "io": "BytesIO StringIO",
    "ipaddress": (
        "collapse_addresses summarize_address_range ip_address ip_network ip_interface IPv4Address IPv6Address IPv4Network "
        "IPv6Network IPv4Interface IPv6Interface v4_int_to_packed v6_int_to_packed"
    ),
    "itertools": (
        "accumulate batched chain combinations combinations_with_replacement "
        "compress count cycle dropwhile filterfalse groupby islice pairwise permutations product repeat starmap takewhile tee zip_longest"
    ),
    "json": "loads dumps",
    "json.decoder": "JSONDecoder",
    "json.encoder": "JSONEncoder encode_basestring encode_basestring_ascii",
    "keyword": "iskeyword issoftkeyword",
    "locale": "normalize",
    "logging": "getLevelName",
    "lzma": "compress decompress is_check_supported",
    "math": (
        "acos acosh asin asinh atan atan2 atanh cbrt ceil comb copysign cos cosh "
        "degrees dist erf erfc exp exp2 expm1 fabs factorial floor fmod frexp "
        "fsum gamma gcd hypot isclose isfinite isinf isnan isqrt lcm ldexp "
        "lgamma log log10 log1p log2 modf nextafter perm pow prod radians "
        "remainder sin sinh sqrt sumprod tan tanh trunc ulp"
    ),
    "nturl2path": "pathname2url url2pathname",
    "operator": (
        "abs add and_ concat contains countOf eq floordiv ge getitem gt "
        "iadd iand iconcat ifloordiv ilshift imod imul index indexOf inv invert "
        "ior ipow irshift is_ is_not isub itruediv ixor le length_hint lshift "
        "lt mod mul ne neg not_ or_ pos pow rshift sub truediv truth xor"
    ),
    "os": "fsencode fsdecode fspath",
    "pathlib": "PurePath PurePosixPath PureWindowsPath",
    # Signed little-endian integers only. Never interpret pickle opcodes.
    "pickle": "encode_long decode_long",
    "platform": "system_alias",
    "plistlib": "dumps",
    "pprint": "PrettyPrinter pformat isreadable isrecursive saferepr",
    "quopri": "decodestring encodestring",
    "re": "compile escape findall finditer fullmatch match search split sub subn",
    "reprlib": "Repr repr",
    "shlex": "join quote split",
    "smtplib": "quoteaddr quotedata",
    "socket": "CMSG_LEN CMSG_SPACE inet_aton inet_ntoa inet_ntop inet_pton htonl htons ntohl ntohs",
    "sqlite3.dbapi2": "complete_statement",
    "ssl": "get_protocol_name cert_time_to_seconds DER_cert_to_PEM_cert PEM_cert_to_DER_cert",
    "stat": (
        "filemode S_IMODE S_IFMT S_ISDIR S_ISCHR S_ISBLK S_ISREG S_ISFIFO "
        "S_ISLNK S_ISSOCK S_ISDOOR S_ISPORT S_ISWHT"
    ),
    "statistics": (
        "NormalDist correlation covariance fmean geometric_mean harmonic_mean "
        "linear_regression mean median median_grouped median_high median_low mode "
        "multimode pstdev pvariance quantiles stdev variance"
    ),
    "string": "Formatter capwords Template",
    "stringprep": (
        "in_table_a1 in_table_b1 in_table_c11 in_table_c11_c12 in_table_c12 "
        "in_table_c21 in_table_c21_c22 in_table_c22 in_table_c3 in_table_c4 "
        "in_table_c5 in_table_c6 in_table_c7 in_table_c8 in_table_c9 "
        "in_table_d1 in_table_d2 map_table_b2 map_table_b3"
    ),
    "struct": "Struct calcsize pack unpack unpack_from iter_unpack",
    "sys": "getdefaultencoding",
    "textwrap": "TextWrapper dedent fill indent shorten wrap",
    "time": "gmtime",
    "token": "ISTERMINAL ISNONTERMINAL ISEOF",
    "tokenize": "TokenInfo any group maybe untokenize",
    "tomllib": "loads",
    # Lexical TOML fragments need just source and an offset, no parser
    # state, file objects or callbacks.
    "tomllib._parser": (
        "is_unicode_scalar_value parse_basic_str_escape parse_hex_char parse_key "
        "parse_key_part parse_literal_str parse_one_line_basic_str parse_multiline_str"
    ),
    "types": "SimpleNamespace MappingProxyType",
    "typing": "get_args get_origin is_typeddict",
    "unicodedata": (
        "bidirectional category combining decimal decomposition digit east_asian_width "
        "is_normalized lookup mirrored name normalize numeric"
    ),
    "unittest.util": (
        "safe_repr sorted_list_difference three_way_cmp unorderable_list_difference"
    ),
    "urllib.parse": (
        "quote quote_plus quote_from_bytes unquote unquote_plus unquote_to_bytes "
        "urlencode urlparse urlsplit urljoin parse_qs parse_qsl urldefrag "
        "urlunsplit urlunparse unwrap " + " ".join(_URL_RESULTS)
    ),
    "uuid": "UUID uuid3 uuid5",
    "wsgiref.util": "guess_scheme request_uri application_uri is_hop_by_hop shift_path_info",
    "xml.etree.ElementPath": "xpath_tokenizer",
    "xml.etree.ElementTree": "Element QName",
    "xml.parsers.expat": "ErrorString",
    "xml.sax.saxutils": "escape unescape quoteattr",
    "xmlrpc.client": "escape",
    "zipfile._path.glob": "translate",
    "zipfile": "ZipInfo",
    "zlib": "crc32 adler32 compress decompress",
}

# Lexical operations only. Even abspath, relpath and expanduser consult
# ambient state. Path, globbing, stat calls and symlink resolution stay out.
_PATHS = (
    "basename commonpath commonprefix dirname isabs join normcase normpath split splitdrive "
    "splitext splitroot"
)
_EXPORTS["posixpath"] = _EXPORTS["ntpath"] = _PATHS

_TEXT = (
    "capitalize center count endswith expandtabs find index isalnum isalpha "
    "isascii isdigit islower isspace istitle isupper join ljust lower lstrip "
    "partition removeprefix removesuffix replace rfind rindex rjust rpartition "
    "rsplit rstrip split splitlines startswith strip swapcase title upper zfill"
)
_NETWORK_COMPARISONS = "address_exclude compare_networks overlaps subnet_of supernet_of"
_NETWORK_METHODS = "hosts subnets supernet " + _NETWORK_COMPARISONS
_SET = "copy difference intersection isdisjoint issubset issuperset symmetric_difference union"
_DECIMAL = (
    "compare compare_signal compare_total compare_total_mag copy_abs "
    "copy_negate copy_sign exp fma is_finite is_infinite is_nan "
    "is_normal is_qnan is_signed is_snan is_subnormal is_zero ln log10 logb "
    "logical_and logical_invert logical_or logical_xor max max_mag min min_mag "
    "next_minus next_plus next_toward normalize number_class quantize radix "
    "remainder_near rotate same_quantum scaleb shift sqrt to_eng_string "
    "to_integral to_integral_exact to_integral_value"
)
_PURE_PATH = (
    "as_posix as_uri is_absolute is_relative_to is_reserved joinpath match "
    "relative_to with_name with_segments with_stem with_suffix"
)
# Avoid constructors with ambient effects even for formatting (ArgumentParser
# uses terminal sizing and gettext). Keep local timezone and clock reads out.
# Methods that change a fresh collection are reviewed separately below.
_MEMBERS = {
    **{("urllib.parse", owner): "geturl" for owner in _URL_RESULTS},
    ("array", "array"): "count index pop tobytes tolist tounicode",
    ("builtins", "bytearray"): _TEXT + " copy decode fromhex hex pop translate",
    ("builtins", "bytes"): _TEXT + " decode fromhex hex maketrans translate",
    ("builtins", "frozenset"): _SET,
    ("builtins", "set"): _SET + " pop",
    ("builtins", "list"): "copy count index pop",
    ("collections", "deque"): "copy count index pop popleft",
    ("builtins", "complex"): "conjugate",
    ("builtins", "dict"): "copy fromkeys get items keys pop popitem values",
    ("builtins", "float"): "as_integer_ratio conjugate fromhex hex is_integer",
    (
        "builtins",
        "int",
    ): "as_integer_ratio bit_count bit_length conjugate from_bytes is_integer to_bytes",
    ("builtins", "memoryview"): "cast hex tobytes tolist",
    ("builtins", "slice"): "indices",
    ("builtins", "range"): "count index",
    ("builtins", "str"): _TEXT
    + " casefold encode isdecimal isidentifier isnumeric isprintable maketrans translate",
    ("builtins", "tuple"): "count index",
    ("calendar", "Calendar"): (
        "getfirstweekday iterweekdays itermonthdates itermonthdays itermonthdays2 "
        "itermonthdays3 itermonthdays4 monthdatescalendar monthdays2calendar "
        "monthdayscalendar yeardatescalendar yeardays2calendar yeardayscalendar"
    ),
    (
        "calendar",
        "TextCalendar",
    ): "formatday formatweek formatweekday formatweekheader formatmonthname formatmonth formatyear",
    (
        "calendar",
        "HTMLCalendar",
    ): "formatday formatweek formatweekday formatweekheader formatmonthname formatmonth formatyear",
    ("collections", "Counter"): "copy elements most_common total",
    (
        "collections",
        "OrderedDict",
    ): "copy fromkeys items keys pop popitem setdefault values",
    ("collections", "UserString"): _TEXT
    + " casefold encode isdecimal isidentifier isnumeric isprintable translate",
    ("collections", "UserList"): "copy count index pop",
    ("collections", "UserDict"): "copy fromkeys get",
    ("collections", "ChainMap"): "copy fromkeys get new_child pop popitem setdefault",
    # Only caller-supplied defaults and overrides. No read, read_file or
    # read_dict: mutating a disposable parser would discard its result.
    ("configparser", "ConfigParser"): "get",
    ("configparser", "RawConfigParser"): (
        "sections has_section has_option defaults optionxform get getboolean getfloat getint"
    ),
    ("csv", "Sniffer"): "has_header",
    ("datetime", "date"): (
        "ctime fromisocalendar fromisoformat fromordinal isocalendar "
        "isoformat isoweekday replace timetuple toordinal weekday"
    ),
    ("datetime", "datetime"): (
        "combine ctime date dst fromisocalendar fromisoformat fromordinal "
        "isocalendar isoformat isoweekday replace "
        "time timetuple timetz toordinal tzname "
        "utcfromtimestamp utcoffset utctimetuple weekday"
    ),
    (
        "datetime",
        "time",
    ): "dst fromisoformat isoformat replace tzname utcoffset",
    ("datetime", "timedelta"): "total_seconds",
    ("datetime", "timezone"): "dst tzname utcoffset",
    ("decimal", "Decimal"): _DECIMAL
    + " canonical is_canonical adjusted as_integer_ratio as_tuple conjugate from_float",
    ("decimal", "Context"): _DECIMAL
    + (
        " Etiny Etop abs add canonical is_canonical copy copy_decimal create_decimal create_decimal_from_float "
        "divide divide_int divmod minus multiply plus power remainder subtract to_sci_string"
    ),
    (
        "difflib",
        "SequenceMatcher",
    ): "find_longest_match get_matching_blocks get_opcodes get_grouped_opcodes ratio quick_ratio real_quick_ratio",
    ("difflib", "HtmlDiff"): "make_table make_file",
    ("difflib", "Differ"): "compare",
    ("doctest", "OutputChecker"): "check_output",
    ("doctest", "DocTestParser"): "parse get_examples",
    ("email.charset", "Charset"): "get_output_charset header_encode body_encode",
    ("email.header", "Header"): "encode",
    (
        "email.message",
        "Message",
    ): "get_content_type get_content_maintype get_content_subtype is_multipart",
    ("email.parser", "Parser"): "parsestr",
    ("email.policy", "EmailPolicy"): "header_source_parse header_max_count",
    # Stateless codecs only, with fixed conversions. Stream readers,
    # registry lookups and codecs that always raise stay out.
    ("encodings.utf_16", "IncrementalEncoder"): "encode",
    ("encodings.utf_32", "IncrementalEncoder"): "encode",
    ("encodings.ascii", "Codec"): "encode decode",
    ("encodings.base64_codec", "Codec"): "encode decode",
    ("encodings.charmap", "Codec"): "encode decode",
    ("encodings.cp1125", "Codec"): "encode decode",
    ("encodings.cp720", "Codec"): "encode decode",
    ("encodings.cp858", "Codec"): "encode decode",
    ("encodings.hex_codec", "Codec"): "encode decode",
    ("encodings.idna", "Codec"): "encode",
    ("encodings.koi8_t", "Codec"): "encode decode",
    ("encodings.palmos", "Codec"): "encode decode",
    ("encodings.punycode", "Codec"): "encode decode",
    ("encodings.quopri_codec", "Codec"): "encode decode",
    ("encodings.raw_unicode_escape", "Codec"): "encode decode",
    ("encodings.unicode_escape", "Codec"): "encode decode",
    ("encodings.latin_1", "Codec"): "encode decode",
    ("encodings.rot_13", "Codec"): "encode decode",
    (
        "fractions",
        "Fraction",
    ): "as_integer_ratio conjugate from_decimal from_float is_integer limit_denominator",
    ("gettext", "NullTranslations"): "gettext ngettext pgettext npgettext",
    ("graphlib", "TopologicalSorter"): "static_order",
    ("html.parser", "HTMLParser"): "get_starttag_text",
    (
        "http.cookiejar",
        "DefaultCookiePolicy",
    ): "allowed_domains blocked_domains is_blocked is_not_allowed",
    ("http.cookies", "BaseCookie"): "output value_decode value_encode",
    ("http.cookies", "SimpleCookie"): "value_decode value_encode",
    ("importlib.metadata._collections", "Pair"): "parse",
    ("io", "BytesIO"): "getbuffer getvalue read read1 readline readlines tell",
    ("io", "StringIO"): "getvalue read readline readlines tell",
    ("ipaddress", "IPv4Network"): _NETWORK_METHODS,
    ("ipaddress", "IPv6Network"): _NETWORK_METHODS,
    ("itertools", "chain"): "from_iterable",
    ("json.decoder", "JSONDecoder"): "decode raw_decode",
    ("json.encoder", "JSONEncoder"): "encode iterencode",
    ("mailbox", "MaildirMessage"): "get_flags get_info get_subdir",
    ("pathlib", "PurePath"): _PURE_PATH,
    ("pathlib", "PurePosixPath"): _PURE_PATH,
    ("pathlib", "PureWindowsPath"): _PURE_PATH,
    ("pprint", "PrettyPrinter"): "pformat isreadable isrecursive",
    ("queue", "Queue"): "empty full qsize",
    ("random", "Random"): (
        "betavariate binomialvariate choice choices expovariate gammavariate gauss "
        "lognormvariate normalvariate paretovariate randbytes randint randrange "
        "sample triangular uniform vonmisesvariate weibullvariate"
    ),
    ("reprlib", "Repr"): "repr repr1 repr_dict repr_list repr_int repr_str",
    ("sched", "scheduler"): "empty",
    (
        "statistics",
        "NormalDist",
    ): "cdf from_samples inv_cdf overlap pdf quantiles samples zscore",
    ("string", "Formatter"): "parse convert_field format_field",
    ("string", "Template"): "get_identifiers is_valid safe_substitute substitute",
    ("struct", "Struct"): "pack unpack unpack_from iter_unpack",
    ("tarfile", "TarInfo"): "isreg isfile isdir issym islnk ischr isblk isfifo isdev",
    ("textwrap", "TextWrapper"): "fill wrap",
    ("threading", "Event"): "is_set",
    ("types", "MappingProxyType"): "copy get items keys values",
    # Request only parses supplied URL and header data. No opener or handler.
    ("urllib.request", "Request"): (
        "get_full_url get_header get_method has_header header_items"
    ),
    (
        "urllib.robotparser",
        "RobotFileParser",
    ): "can_fetch crawl_delay request_rate site_maps",
    ("wsgiref.headers", "Headers"): "get get_all items keys values",
    (
        "xml.dom.minidom",
        "Element",
    ): "getAttribute getAttributeNS hasAttribute hasAttributeNS hasAttributes",
    ("xml.etree.ElementTree", "Element"): "get items keys",
    ("xml.sax.xmlreader", "AttributesImpl"): (
        "get getLength getNameByQName getNames getQNameByName getQNames getType "
        "getValue getValueByQName items keys values"
    ),
    ("xmlrpc.client", "Marshaller"): "dumps",
    ("xml.sax.xmlreader", "InputSource"): "getSystemId getPublicId getEncoding",
    ("zipfile", "ZipInfo"): "is_dir",
}

# Each module binds a distinct, fixed CPython character mapping. Never accept
# a caller-supplied mapping name, registry lookup or stream constructor.
_MULTIBYTE = {
    f"encodings.{name}": f"_codecs_{provider}"
    for provider, names in {
        "cn": "gb2312 gbk gb18030 hz",
        "hk": "big5hkscs",
        "jp": (
            "cp932 euc_jp euc_jis_2004 euc_jisx0213 "
            "shift_jis shift_jis_2004 shift_jisx0213"
        ),
        "kr": "cp949 euc_kr johab",
        "tw": "big5 cp950",
        "iso2022": (
            "iso2022_jp iso2022_jp_1 iso2022_jp_2 iso2022_jp_2004 "
            "iso2022_jp_3 iso2022_jp_ext iso2022_kr"
        ),
    }.items()
    for name in names.split()
}
# Legacy text files often use an explicit Western, Central European or
# Windows code page. These stateless modules have separate character tables.
_CHARMAPS = {
    "encodings.cp437",
    "encodings.cp850",
    "encodings.cp1250",
    "encodings.cp1251",
    "encodings.cp1252",
    "encodings.cp1253",
    "encodings.cp1254",
    "encodings.cp1255",
    "encodings.cp1256",
    "encodings.cp1257",
    "encodings.cp1258",
    "encodings.iso8859_2",
    "encodings.iso8859_15",
    "encodings.koi8_r",
    "encodings.koi8_u",
    "encodings.mac_roman",
}
_HEX_CODECS = _CHARMAPS.union(_MULTIBYTE)
for _module in _HEX_CODECS:
    _MEMBERS[_module, "Codec"] = "encode decode"

# Reading a descriptor can run code. Review it independently of methods,
# even for a type whose constructor is already available.
_IP_FLAGS = (
    "is_global is_link_local is_loopback is_multicast is_private is_reserved "
    "is_unspecified packed"
)
_INTERFACE = "hostmask ip with_hostmask with_netmask with_prefixlen"
_NETWORK_DETAILS = (
    "broadcast_address hostmask num_addresses prefixlen with_hostmask with_netmask "
    "with_prefixlen is_global is_link_local is_loopback is_multicast is_private "
    "is_reserved is_unspecified"
)
_DATE_PARTS = "year month day"
_TIME_PARTS = "hour minute second microsecond fold tzinfo"
_PROPERTIES = {
    ("array", "array"): "itemsize typecode",
    ("builtins", "complex"): "imag real",
    (
        "builtins",
        "memoryview",
    ): "format itemsize nbytes shape strides ndim readonly obj",
    ("collections", "ChainMap"): "parents",
    ("collections", "deque"): "maxlen",
    ("csv", "DictReader"): "fieldnames",
    ("datetime", "date"): _DATE_PARTS,
    ("datetime", "time"): _TIME_PARTS,
    ("datetime", "datetime"): _DATE_PARTS + " " + _TIME_PARTS,
    ("datetime", "timedelta"): "days seconds microseconds",
    ("email.headerregistry", "Address"): "addr_spec domain username",
    ("fractions", "Fraction"): "denominator numerator",
    ("http", "HTTPMethod"): "description",
    ("http", "HTTPStatus"): (
        "phrase description is_informational is_success is_redirection "
        "is_client_error is_server_error"
    ),
    ("ipaddress", "IPv4Address"): _IP_FLAGS,
    ("ipaddress", "IPv6Address"): _IP_FLAGS
    + " ipv4_mapped is_site_local scope_id sixtofour teredo",
    ("ipaddress", "IPv4Interface"): _INTERFACE,
    ("ipaddress", "IPv6Interface"): _INTERFACE + " is_loopback is_unspecified",
    ("ipaddress", "IPv4Network"): _NETWORK_DETAILS,
    ("ipaddress", "IPv6Network"): _NETWORK_DETAILS + " is_site_local",
    ("pathlib", "PurePath"): "anchor drive name parent parts root stem suffix suffixes",
    ("statistics", "NormalDist"): "mean median mode stdev variance",
    ("struct", "Struct"): "format size",
    ("tokenize", "TokenInfo"): "exact_type",
    ("uuid", "UUID"): (
        "bytes bytes_le clock_seq clock_seq_hi_variant clock_seq_low fields hex int "
        "node time time_hi_version time_low time_mid urn variant version"
    ),
}
_READABLE = {
    (module, f"{owner}.{name}")
    for (module, owner), names in _PROPERTIES.items()
    for name in names.split()
}


def readable_property(module, name):
    return (module, name) in _READABLE


_REVIEWED = {
    (module, name) for module, names in _EXPORTS.items() for name in names.split()
}
_REVIEWED.update(_READABLE)
_REVIEWED.update(
    (module, f"{owner}.{name}")
    for (module, owner), names in _MEMBERS.items()
    for name in names.split()
)


# A mutator needs a visible post-call value before the worker exits. Never
# infer these permissions from a None return annotation or a class grant.
_CHANGES = {
    ("builtins", "list"): "append extend insert remove reverse sort",
    ("builtins", "bytearray"): "append extend insert remove reverse",
    ("builtins", "dict"): "setdefault update",
    ("builtins", "set"): (
        "add difference_update discard intersection_update remove symmetric_difference_update update"
    ),
    (
        "collections",
        "deque",
    ): "append appendleft extend extendleft insert remove reverse rotate",
    ("collections", "Counter"): "subtract update",
    ("collections", "UserDict"): "pop popitem setdefault update",
    ("collections", "ChainMap"): "update",
    ("collections", "UserList"): "append clear extend insert remove reverse sort",
    ("collections", "OrderedDict"): "move_to_end",
    (
        "array",
        "array",
    ): "append byteswap extend frombytes fromlist fromunicode insert remove reverse",
}
_CHANGED_RECEIVERS = {
    (module, f"{owner}.{name}")
    for (module, owner), names in _CHANGES.items()
    for name in names.split()
}
_REVIEWED.update(_CHANGED_RECEIVERS)


# These functions mutate their first positional argument. Only project a
# fresh JSON collection built for this call. Existing scalar-returning
# operations keep their original result shape.
_CHANGED_ARGUMENTS = {
    ("heapq", "heapify"): "x",
    ("heapq", "heappush"): "heap",
    ("heapq", "heapify_max"): "x",
    ("heapq", "heappush_max"): "heap",
    ("heapq", "heappop_max"): "heap",
    ("heapq", "heappushpop_max"): "heap",
    ("heapq", "heapreplace_max"): "heap",
    ("bisect", "insort_left"): "a",
    ("bisect", "insort_right"): "a",
    ("operator", "setitem"): "a",
    ("operator", "delitem"): "a",
}
_REVIEWED.update(_CHANGED_ARGUMENTS)


def receiver_result(module, name):
    if (module, name) in _CHANGED_RECEIVERS:
        return (
            "mapping"
            if name.partition(".")[0]
            in {"Counter", "OrderedDict", "dict", "ChainMap", "UserDict"}
            else "sequence"
        )
    return None


def reviewed_names(modules):
    """Search hints only. The selected interpreter must still describe each name."""
    hints = {}
    for module, name in sorted(_REVIEWED):
        if module in modules and modules[module]["available"]:
            hints.setdefault(module, []).append(name)
    return hints


def permitted(module, name):
    """Only a reviewed module and exact public operation can be selected."""
    return (
        isinstance(module, str)
        and isinstance(name, str)
        and (module, name) in _REVIEWED
    )


# A registry lookup can import an encoding module even when it ultimately
# rejects the name. Compare spellings without consulting the registry.
_TEXT_CODECS = frozenset(
    [
        "ascii",
        "us-ascii",
        "latin1",
        "latin-1",
        "iso8859-1",
        "iso-8859-1",
        "cp1252",
        "utf8",
        "utf-8",
        "utf-8-sig",
        "utf-16",
        "utf-16-le",
        "utf-16-be",
        "utf-32",
        "utf-32-le",
        "utf-32-be",
        "unicode-escape",
        "raw-unicode-escape",
    ]
)
# Only codecs.encode/decode accept text-to-text or bytes-to-bytes transforms.
_TRANSFORMS = frozenset(
    [
        "rot13",
        "rot-13",
        "base64",
        "base-64",
        "base64-codec",
        "hex",
        "hex-codec",
        "quopri",
        "quotedprintable",
        "quoted-printable",
        "quopri-codec",
        "bz2",
        "bz2-codec",
        "uu",
        "uu-codec",
        "zip",
        "zlib",
        "zlib-codec",
    ]
)
_ERRORS = frozenset(
    [
        "strict",
        "ignore",
        "replace",
        "backslashreplace",
        "xmlcharrefreplace",
        "namereplace",
        "surrogateescape",
        "surrogatepass",
    ]
)


def _check_encoding(field, value, *, transforms=False):
    if isinstance(value, str) and value.isascii():
        spelling = value.lower().replace("_", "-")
        if spelling in _TEXT_CODECS or (transforms and spelling in _TRANSFORMS):
            return
    raise ValueError(
        f"{field} — choose a reviewed encoding such as utf-8, ascii or latin-1."
    )


def validate_inputs(module, name, values):
    """Check raw explorer selections before binding. This grants no operation."""
    # Earlier Python versions otherwise read the clock for the gzip header.
    if (module, name) == ("gzip", "compress") and values.get("mtime") is None:
        raise ValueError("mtime — supply a timestamp, or 0 for reproducible output.")
    # normalize_encoding only edits punctuation. Its argument is the data.
    if (module, name) == ("encodings", "normalize_encoding"):
        return
    for key, value in values.items():
        if value is None:
            continue  # Null cannot select a codec or error handler.
        field = key.removeprefix("new.")
        if field in ("encoding", "charset", "input_charset", "fallback_charset"):
            _check_encoding(
                key,
                value,
                transforms=module == "codecs" and name in ("encode", "decode"),
            )
        elif field == "errors" and (not isinstance(value, str) or value not in _ERRORS):
            raise ValueError(
                f"{key} — choose a reviewed error handler such as strict or replace."
            )

    if (module, name) == ("tokenize", "untokenize") and values.get("iterable"):
        # Both token-pair and full token streams can select an output codec.
        # Match the worker's JSON conversion. No imports during discovery.
        from json import loads
        from token import ENCODING

        tokens = loads(values["iterable"])
        if not isinstance(tokens, list):
            raise ValueError("iterable — enter a JSON array of tokens.")
        for token in tokens:
            if isinstance(token, list) and len(token) >= 2 and token[0] == ENCODING:
                _check_encoding("iterable ENCODING token", token[1])
