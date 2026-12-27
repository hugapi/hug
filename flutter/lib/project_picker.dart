import 'package:material_ui/material_ui.dart';

part 'library_review.dart';

typedef ProjectData = Map<String, dynamic>;

/// Navigation reads source. Only explicit review can transition to a live app.
class ProjectPicker extends StatefulWidget {
  const ProjectPicker({
    super.key,
    required this.initial,
    required this.request,
    required this.opened,
  });
  final ProjectData initial;
  final Future<ProjectData> Function(ProjectData) request;
  final void Function(ProjectData) opened;

  @override
  State<ProjectPicker> createState() => _PickerState();
}

class _PickerState extends State<ProjectPicker> {
  late ProjectData _view = widget.initial;
  final _search = TextEditingController();
  bool _busy = false;
  String? _error;
  String get _module => _view['module'] ?? '';
  bool get _results => _view.containsKey('query');
  bool get _library => _view.containsKey('library');
  bool get _compiled => _library && _view['compiled'] == true;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _send(ProjectData message) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final response = await widget.request(message);
      if (!mounted) return;
      if (response['project'] case final ProjectData project) {
        _view = project;
        _error = null;
        _search.clear();
      } else if (response['root'] != null || response['sign_in'] != null) {
        widget.opened(response);
      } else {
        _error = response['error'] ?? 'Refresh the project and try again.';
      }
    } catch (_) {
      _error = 'Could not confirm the result. Check the app before reopening.';
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _browse(String module) => _send({'action': 'browse', 'module': module});

  void _find(String text) {
    if (_library) {
      final member = text.trim();
      if (member.isNotEmpty) {
        _browse(member.startsWith('$_module.') ? member : '$_module.$member');
      }
      return;
    }
    if (text.trim().isNotEmpty) {
      _send({'action': 'search', 'query': text.trim()});
    }
  }

  Future<void> _confirm() async {
    final contentOnly = _view['content_only'] == true;
    final approved = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Open ${_view['file']}?'),
        scrollable: true,
        content: contentOnly
            ? const Text(
                'This screen displays saved content without importing the module or running any tools.',
              )
            : Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 10,
                children: [
                  const Text(
                    'Opening runs Python code, including imports, with your local permissions.',
                  ),
                  if ((_view['initializers'] as List).isNotEmpty)
                    Text('Package files: ${_view['initializers'].join(', ')}'),
                  if (_view['capability'] == 'page')
                    const Text(
                      'This opens the authored root page and its readers.',
                    )
                  else
                    for (final section in _view['sections'])
                      Text(
                        "${section['label'] ?? 'Tools'}: ${section['names'].join(', ')}",
                      ),
                  const Text(
                    'Open only if you trust the module and its dependencies.',
                  ),
                ],
              ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(contentOnly ? 'Open screen' : 'Trust and open'),
          ),
        ],
      ),
    );
    if (!mounted || approved != true) return;
    await _send({
      'action': 'activate',
      'review': _view['review'],
      'trusted': true,
    });
  }

  Widget _entries() {
    final query = _search.text.trim().toLowerCase();
    final entries =
        <ProjectData>[
          for (final item in _view['modules'] ?? const [])
            {
              'title': item['name'],
              'detail': item['kind'],
              if ((_library && item['kind'] == 'compiled') ||
                  const [
                    'source',
                    'package',
                    'namespace',
                  ].contains(item['kind']))
                'module': item['name'],
            },
          for (final item in _view['matches'] ?? const [])
            {
              'title':
                  "${item['module']}.${item['name']}${item['signature'] ?? ''}",
              'detail': item['doc'],
              'module': item['module'],
            },
          for (final item in _view['callables'] ?? const [])
            {
              'title': "${item['name']}${item['signature'] ?? ''}",
              if (_library) 'module': "$_module.${item['name']}",
              'detail': [
                if (item['evidence'] != 'source')
                  "${item['evidence']} · ${item['origin']}",
                if (item['authored_surfaces'] != null)
                  item['authored_surfaces'].join(', '),
                if ((item['doc'] ?? '').isNotEmpty) item['doc'],
              ].join('\n'),
            },
        ]..removeWhere(
          (item) => !"${item['title']} ${item['detail']}"
              .toLowerCase()
              .contains(query),
        );
    if (entries.isEmpty) {
      return Center(
        child: Text(
          _compiled
              ? 'Compiled module. Enter a public function name above to review it, for example sqrt in math.'
              : 'No matching public declarations.',
        ),
      );
    }
    return ListView.builder(
      key: ValueKey((_module, _view['query'])),
      itemCount: entries.length,
      itemBuilder: (context, index) {
        final entry = entries[index];
        final target = entry['module'];
        return ListTile(
          title: Text(entry['title']),
          subtitle: (entry['detail'] ?? '') == ''
              ? null
              : Text(entry['detail']),
          trailing: target == null ? null : const Icon(Icons.chevron_right),
          onTap: target == null || _busy ? null : () => _browse(target),
        );
      },
    );
  }

  // Linux exposes the icon's label as the button name, not its tooltip.
  Widget _iconButton(String label, IconData icon, VoidCallback? onPressed) =>
      Tooltip(
        message: label,
        excludeFromSemantics: true,
        child: IconButton(
          icon: Icon(icon, semanticLabel: label),
          onPressed: onPressed,
        ),
      );

  @override
  Widget build(BuildContext context) {
    final title = _results
        ? 'Search · ${_view['query']}'
        : _module.isEmpty
        ? 'Project'
        : _module.replaceAll('.', ' / ');
    final scope = _view['scope'] as String? ?? '';
    final up = _module.split('.')..removeLast();
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 840),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            spacing: 12,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  if (_results || (_library ? up.isNotEmpty : _module != scope))
                    _iconButton(
                      'Up to parent',
                      Icons.arrow_back,
                      _busy
                          ? null
                          : () => _browse(_results ? scope : up.join('.')),
                    ),
                  Expanded(
                    child: Semantics(
                      header: true,
                      child: Text(
                        title,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: Theme.of(context).textTheme.headlineSmall,
                      ),
                    ),
                  ),
                  _iconButton(
                    'Refresh',
                    Icons.refresh,
                    _busy
                        ? null
                        : () => _results
                              ? _find(_view['query'])
                              : _browse(_module),
                  ),
                ],
              ),
              if (_library) Text(_origin(_view['library'])),
              if (_view['function'] == null) ...[
                const Text('Browse without importing modules.'),
                TextField(
                  controller: _search,
                  enabled: !_busy,
                  textInputAction: TextInputAction.search,
                  onChanged: (_) => setState(() {}),
                  onSubmitted: _find,
                  decoration: InputDecoration(
                    labelText: _compiled ? 'Function name' : 'Filter this list',
                    suffixIcon: _iconButton(
                      _library
                          ? 'Review by name'
                          : scope.isEmpty
                          ? 'Search whole project'
                          : 'Search package $scope',
                      Icons.search,
                      _busy || _search.text.trim().isEmpty
                          ? null
                          : () => _find(_search.text),
                    ),
                  ),
                ),
              ],
              if (_busy) const LinearProgressIndicator(),
              if (_error != null)
                Semantics(
                  liveRegion: true,
                  child: Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                ),
              if (_view['truncated'] == true || (_view['skipped'] ?? 0) != 0)
                const Text(
                  'Partial results. Narrow your search or check skipped files.',
                ),
              if ((_view['warnings'] ?? const []).isNotEmpty)
                Text(
                  _view['warnings'].join('\n'),
                  maxLines: 3,
                  overflow: TextOverflow.ellipsis,
                ),
              if (_view['function'] case final ProjectData details)
                Expanded(
                  child: _LibraryReview(
                    key: ObjectKey(details),
                    details: details,
                    module: _module,
                    origin: _origin(_view['library']),
                    enabled: !_busy && _error == null,
                    send: _send,
                  ),
                )
              else
                Expanded(child: _entries()),
              if (_view['review'] != null)
                FilledButton(
                  onPressed: _busy || _error != null ? null : _confirm,
                  child: Text('Review ${_view['file']}'),
                )
              else if (_view['requires_context'] == true)
                const Text(
                  'This page needs private inputs. For a protected page, open its file with --sign-in or use Run on the page in hug studio.',
                )
              else if (!_library &&
                  !_results &&
                  _module.isNotEmpty &&
                  (_view['modules'] as List).isEmpty)
                const Text(
                  'Browse only. Choose a source module with supported public tools or an authored page.',
                ),
            ],
          ),
        ),
      ),
    );
  }
}
