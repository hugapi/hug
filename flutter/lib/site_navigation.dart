part of 'application.dart';

/// Keep page drafts separate. Only the visible page gets a current view token.
class _Site extends StatefulWidget {
  const _Site({
    required this.initial,
    required this.navigation,
    required this.request,
    required this.refreshOnResume,
  });
  final Data initial;
  final Data navigation;
  final Request request;
  final bool refreshOnResume;
  @override
  State<_Site> createState() => _SiteState();
}

class _SiteState extends State<_Site> {
  late Data _nav = widget.navigation;
  String get _current => _nav['route'];
  late final _pages = <String, Data>{_current: widget.initial};
  bool _opening = false;
  int _writes = 0;
  String? _error;

  double get spacing => switch (_nav['theme']['spacing']) {
    'compact' => 10,
    'spacious' => 28,
    _ => 18,
  };

  Future<Data> _request(String page, Data message) async {
    if (message['action'] == 'open') return {'root': _pages[page]};
    if (page != _current || _opening) {
      return {'error': 'Wait for the page to open.'};
    }
    final write = message['action'] == 'submit';
    if (write) _writes++;
    final Data result;
    try {
      result = await widget.request({...message, 'view': _nav['view']});
    } finally {
      if (write) _writes--;
    }
    if (write &&
        result.containsKey('result') &&
        result['next_page'] is String) {
      final view = _nav['view'];
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && view == _nav['view']) {
          visit(result['next_page']);
        }
      });
    }
    return result;
  }

  Future<void> visit([String? path]) async {
    if (_opening || path == _current) return;
    if (_writes > 0) {
      setState(() => _error = 'Wait for the result before changing pages.');
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() {
      _opening = true;
      _error = null;
    });
    try {
      final result = await widget.request({
        'action': path == null ? 'back' : 'navigate',
        'path': ?path,
        'view': _nav['view'],
      });
      if (!mounted) return;
      final next = result['navigation'];
      if (next is Data && result['root'] is Data) {
        _nav = next;
        _pages[_current] = result['root'];
      } else {
        _error = result['error'] ?? 'Could not open this page.';
      }
    } catch (_) {
      _error = 'Could not confirm which page is open. Reopen the app.';
    } finally {
      if (mounted) setState(() => _opening = false);
    }
  }

  ThemeData _theme(BuildContext context) {
    final current = Theme.of(context);
    final style = _nav['theme'];
    final accent = style['accent'];
    final theme = accent is String && !MediaQuery.highContrastOf(context)
        ? hugTheme(
            current.brightness,
            accent: Color(
              0xff000000 | int.parse(accent.substring(1), radix: 16),
            ),
          )
        : current;
    final text = theme.textTheme;
    return theme.copyWith(
      textTheme: switch (style['font']) {
        'mono' => text.apply(fontFamily: 'monospace'),
        'serif' => text.apply(fontFamily: 'serif'),
        'serif-headings' => text.copyWith(
          headlineMedium: text.headlineMedium?.copyWith(fontFamily: 'serif'),
          headlineSmall: text.headlineSmall?.copyWith(fontFamily: 'serif'),
        ),
        _ => text,
      },
    );
  }

  @override
  Widget build(BuildContext context) => Theme(
    data: _theme(context),
    child: Column(
      children: [
        if (_nav['back'] || (_nav['menu'] as List).isNotEmpty)
          ConstrainedBox(
            constraints: BoxConstraints(
              maxHeight: MediaQuery.sizeOf(context).height * .25,
            ),
            child: SingleChildScrollView(
              child: Wrap(
                spacing: 8,
                children: [
                  if (_nav['back'])
                    IconButton(
                      tooltip: 'Back',
                      onPressed: _opening ? null : visit,
                      icon: const Icon(Icons.arrow_back),
                    ),
                  for (final link in _nav['menu']) _PageLink(link: link),
                ],
              ),
            ),
          ),
        if (_opening) const LinearProgressIndicator(),
        if (_error != null) Semantics(liveRegion: true, child: Text(_error!)),
        Expanded(
          child: IgnorePointer(
            ignoring: _opening,
            child: ExcludeFocus(
              excluding: _opening,
              child: IndexedStack(
                index: _pages.keys.toList().indexOf(_current),
                children: [
                  for (final page in _pages.keys)
                    TickerMode(
                      key: ValueKey(page),
                      enabled: page == _current,
                      child: ApplicationPage(
                        refreshOnResume: widget.refreshOnResume,
                        request: (message) => _request(page, message),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ],
    ),
  );
}

class _PageLink extends StatelessWidget {
  const _PageLink({required this.link});
  final Data link;

  @override
  Widget build(BuildContext context) {
    final site = context.findAncestorStateOfType<_SiteState>();
    final path = link['path'] as String?;
    final unavailable = site == null || path == null;
    final active = !unavailable && path == site._current;
    return Semantics(
      selected: active,
      child: TextButton(
        onPressed: unavailable || active ? null : () => site.visit(path),
        child: Text(
          unavailable ? "${link['text']} (unavailable)" : link['text'],
        ),
      ),
    );
  }
}
