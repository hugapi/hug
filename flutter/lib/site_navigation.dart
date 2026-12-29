part of 'application.dart';

/// Keep page drafts separate. Only the visible page gets a current view token.
class _Site extends StatefulWidget {
  const _Site({
    required this.initial,
    required this.navigation,
    required this.request,
    required this.guarded,
    required this.refreshOnResume,
  });
  final Data initial;
  final Data navigation;
  final Request request;
  final bool guarded;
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
  DialogRoute<bool>? _confirmation;

  @override
  void dispose() {
    final route = _confirmation;
    if (route != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (route.isActive) route.navigator?.removeRoute(route);
      });
    }
    super.dispose();
  }

  bool _unknown = false;
  String? _error;

  Data get _style => (_nav['theme'] as Map).cast<String, dynamic>();
  double? get spacing =>
      _style['spacing'] == null ? null : hugSiteSpacing(_style);

  Future<Data> _request(String page, Data message) async {
    if (message['action'] == 'open') return {'root': _pages[page]};
    if (_unknown || page != _current || _opening) {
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
    if (!widget.guarded &&
        write &&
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
    if (_opening || _confirmation != null || _unknown || path == _current) return;
    if (_writes == 0 && widget.guarded && _hasForm(_pages[_current]!)) {
      final route = DialogRoute<bool>(
        context: context,
        builder: (dialog) => AlertDialog(
          scrollable: true,
          title: const Text('Leave this page?'),
          content: const Text(
            'Unsent entries will be discarded. Access is checked again each time you open a protected page.',
          ),
          actions: [
            TextButton(
              autofocus: true,
              onPressed: () => Navigator.pop(dialog, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialog, true),
              child: const Text('Leave page'),
            ),
          ],
        ),
      );
      _confirmation = route;
      final leave = await Navigator.of(context).push(route);
      _confirmation = null;
      if (!mounted || leave != true) return;
    }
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
      if (next is Data &&
          result['root'] is Data &&
          (next['protected'] == true) == widget.guarded &&
          (!widget.guarded ||
              (next['view'] is String &&
                  next['view'] != _nav['view'] &&
                  next['route'] is String &&
                  next['route'] != _current &&
                  (path == null || next['route'] == path)))) {
        // A protected page is always rebuilt after authorization. Never
        // restore the previous form, table or scroll state from our cache.
        if (widget.guarded) _pages.clear();
        _nav = next;
        _pages[_current] = result['root'];
      } else {
        _error = result['error'] ?? 'Could not open this page.';
        if (widget.guarded && result['error'] == null) _unknown = true;
      }
    } catch (_) {
      _unknown = widget.guarded;
      _error = 'Could not confirm which page is open. Reopen the app.';
    } finally {
      if (mounted) setState(() => _opening = false);
    }
  }

  static bool _hasForm(Data node) =>
      node['kind'] == 'form' ||
      (node['children'] as List? ?? const []).cast<Data>().any(_hasForm);

  @override
  Widget build(BuildContext context) => _unknown
      ? const Center(
          child: Text('Could not confirm which page is open. Reopen the app.'),
        )
      : _body(context);

  Widget _body(BuildContext context) => Theme(
    data: hugSiteTheme(context, _style),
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
                    Tooltip(
                      message: 'Back',
                      excludeFromSemantics: true,
                      child: IconButton(
                        onPressed: _opening ? null : visit,
                        icon: const Icon(
                          Icons.arrow_back,
                          semanticLabel: 'Back',
                        ),
                      ),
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
    final scheme = Theme.of(context).colorScheme;
    return Semantics(
      selected: active,
      child: TextButton(
        // A current destination cannot be activated, but it still orients the reader.
        style: active
            ? TextButton.styleFrom(
                disabledForegroundColor: scheme.onSecondaryContainer,
                disabledBackgroundColor: scheme.secondaryContainer,
              )
            : null,
        onPressed: unavailable || active ? null : () => site.visit(path),
        child: Text(
          unavailable ? "${link['text']} (unavailable)" : link['text'],
        ),
      ),
    );
  }
}
