import 'dart:collection';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'controls.dart';
import 'launch_actions.dart';
import 'projection.dart';
import 'storage_inspector.dart';
import 'data_model.dart';
import 'pages.dart' show editPages;
import 'new_function.dart';
import 'visual_binding.dart';
import 'visual_design.dart';
import 'visual_inspector.dart';
import 'visual_properties.dart' show VisualProperties;
import 'visual_preview.dart';
import 'visual_record.dart';
import 'visual_style.dart';
import 'visual_palette.dart';

part 'explorer_modules.dart';
part 'visual_canvas.dart';
part 'visual_move.dart';
part 'visual_bind_picker.dart';
part 'sketch_module.dart';
part 'visual_modules.dart';
part 'visual_connections.dart';
part 'explorer_layout.dart';
part 'explorer_tree.dart';
part 'explorer_library.dart';
part 'explorer_binding.dart';

/// A blank canvas has no project identity, discovered tools or Run target.
/// Only a reviewed proposal can create its first files.
Data blankPlan(Data project) => <String, dynamic>{
  if (project['adaptive_history'] != null)
    'history': project['adaptive_history'],
  'visual': <String, dynamic>{
    'editable': true,
    'version': 1,
    'blank': true,
    if ((project['targets'] as List? ?? const []).isNotEmpty)
      'attach_only': true,
    'revision': 'blank',
    'scope': 'New application',
    'layout': 'stack',
    'tools': <String, dynamic>{},
    'design': <String, dynamic>{
      'blocks': <Data>[],
      'results': <String, dynamic>{},
    },
  },
};

/// A choice always comes from the current editor catalog, never a row index.
Future<int?> explore(BuildContext context, Request request, Data project) =>
    Navigator.of(context).push<int>(
      MaterialPageRoute<int>(
        builder: (_) => _Project(request, project),
        fullscreenDialog: true,
      ),
    );

List<Data> _items(dynamic values) => (values as List? ?? const []).cast<Data>();
List<String> _strings(dynamic values) =>
    (values as List? ?? const []).cast<String>();
String _file(Data item) => (item['file'] as String).replaceAll('\\', '/');
String _key(Data item) => '${_file(item)}:${item['name']}';
String _failure(Object error) => error is FormatException
    ? error.message
    : 'Could not complete this request. Check the files and refresh.';

class _Notice extends StatelessWidget {
  const _Notice(this.text, {this.error = false});
  final String text;
  final bool error;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Semantics(
      liveRegion: true,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 6),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: error ? scheme.errorContainer : scheme.secondaryContainer,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Text(
          text,
          style: TextStyle(
            color: error
                ? scheme.onErrorContainer
                : scheme.onSecondaryContainer,
          ),
        ),
      ),
    );
  }
}

// Retain the pending edit in the caller. A cancellation never confirms it.
Future<bool> _confirm(
  BuildContext context, {
  required String title,
  required String message,
  required String accept,
  String? diff,
  String? consent,
}) async {
  bool checked = false;
  return await showDialog<bool>(
        context: context,
        builder: (context) => StatefulBuilder(
          builder: (context, change) => AlertDialog(
            scrollable: true,
            insetPadding: const EdgeInsets.all(14),
            title: Text(title),
            content: SizedBox(
              width: 610,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 14,
                children: [
                  Text(message),
                  if (diff != null)
                    SelectionArea(
                      child: ColoredBox(
                        color: Theme.of(context)
                            .colorScheme
                            .surfaceContainerHigh,
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Text(
                            diff,
                            style: const TextStyle(
                              fontFamily: 'monospace',
                              height: 1.5,
                            ),
                          ),
                        ),
                      ),
                    ),
                  if (consent != null)
                    CheckboxListTile(
                      contentPadding: EdgeInsets.zero,
                      controlAffinity: ListTileControlAffinity.leading,
                      title: Text(consent),
                      value: checked,
                      onChanged: (v) => change(() => checked = v == true),
                    ),
                ],
              ),
            ),
            actions: [
              TextButton(
                autofocus: true,
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: consent == null || checked
                    ? () => Navigator.pop(context, true)
                    : null,
                child: Text(accept),
              ),
            ],
          ),
        ),
      ) ??
      false;
}

Widget _trail(Map<String, String> names, void Function(String)? visit) => Wrap(
  crossAxisAlignment: WrapCrossAlignment.center,
  children: [
    for (final item in names.entries) ...[
      if (item.key != names.keys.first)
        const Icon(Icons.chevron_right, size: 18),
      if (item.key == names.keys.last)
        Padding(
          padding: const EdgeInsets.all(10),
          child: Semantics(
            header: true,
            child: Text(
              item.value,
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
          ),
        )
      else
        TextButton(
          onPressed: visit == null ? null : () => visit(item.key),
          child: Text(item.value),
        ),
    ],
  ],
);

bool _match(String query, Iterable<dynamic> text) {
  if (query.trim().isEmpty) return true;
  final values = text.whereType<String>().join(' ').toLowerCase();
  return query
      .toLowerCase()
      .trim()
      .split(RegExp(r'\s+'))
      .every(values.contains);
}

// File and module lists can contain thousands of entries. Keep just their
// search box mounted so Ctrl/Cmd+F can scroll it into view from any row.
class _Search extends StatefulWidget {
  const _Search(
    this.controller,
    this.focus,
    this.changed, {
    required this.hint,
    this.enter,
  });
  final TextEditingController controller;
  final FocusNode focus;
  final VoidCallback changed;
  final String hint;
  final VoidCallback? enter;

  @override
  State<_Search> createState() => _SearchState();
}

class _SearchState extends State<_Search> with AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true;
  @override
  Widget build(BuildContext context) {
    super.build(context);
    return Semantics(
      container: true,
      child: TextField(
        focusNode: widget.focus,
        controller: widget.controller,
        onChanged: (_) => widget.changed(),
        onSubmitted: widget.enter == null ? null : (_) => widget.enter!(),
        textInputAction: TextInputAction.search,
        decoration: InputDecoration(
          prefixIcon: const Icon(Icons.search),
          labelText: widget.hint,
          suffixIcon: widget.controller.text.isEmpty
              ? null
              : IconButton(
                  tooltip: 'Clear search',
                  icon: const Icon(Icons.close),
                  onPressed: () {
                    widget.controller.clear();
                    widget.changed();
                    widget.focus.requestFocus();
                  },
                ),
        ),
      ),
    );
  }
}

Widget _shortcuts(FocusNode search, Widget child, {VoidCallback? showSearch}) {
  void find() {
    showSearch?.call();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final context = search.context;
      if (context != null && context.mounted) {
        search.requestFocus();
        Scrollable.ensureVisible(context);
      }
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  return CallbackShortcuts(
    bindings: {
      const SingleActivator(LogicalKeyboardKey.escape): () {
        final context = search.context;
        if (context != null && ModalRoute.of(context)?.isCurrent == true)
          Navigator.maybePop(context);
      },
      const SingleActivator(LogicalKeyboardKey.keyF, control: true): find,
      const SingleActivator(LogicalKeyboardKey.keyF, meta: true): find,
    },
    child: Focus(autofocus: true, skipTraversal: true, child: child),
  );
}

class _Registration extends StatelessWidget {
  const _Registration(this.surfaces, this.selected, this.pick);
  final Set<String> surfaces;
  final String? selected;
  final ValueChanged<String?> pick;

  @override
  Widget build(BuildContext context) => DropdownButtonFormField<String>(
    key: ValueKey(selected),
    initialValue: selected ?? '',
    isExpanded: true,
    decoration: const InputDecoration(labelText: 'Registration'),
    items: [
      const DropdownMenuItem(value: '', child: Text('All entries')),
      const DropdownMenuItem(
        value: 'direct',
        child: Text('Direct registrations'),
      ),
      for (final name in surfaces.toList()..sort())
        DropdownMenuItem(value: name, child: Text(name.toUpperCase())),
    ],
    onChanged: (value) => pick(value == '' ? null : value),
  );
}

bool _registered(String? selected, List<String> surfaces) =>
    selected == null ||
    (selected == 'direct' ? surfaces.isNotEmpty : surfaces.contains(selected));

// Only convert catalogued folder segments, never a filename or a search term.
// In particular a directory literally named "a.b" is not package a/b.
String? _packageName(String name, String separator) {
  final parts = name.split(separator);
  final public = RegExp(r'^[A-Za-z][A-Za-z0-9_]*$');
  if (name.length > 1024 ||
      parts.length > 32 ||
      !parts.every(public.hasMatch)) {
    return null;
  }
  return parts.join('.');
}

String? _browserScope(Data project, String scope, List<Data> scopes) {
  if (project['project_browser'] != true) return null;
  if (scope == 'project') return '';
  final folder = scopes.where((s) => s['scope'] == scope).singleOrNull;
  if (folder?['kind'] != 'package') return null;
  return _packageName(_scopeName(scope), '/');
}

class _Project extends StatefulWidget {
  const _Project(this.request, this.project);
  final Request request;
  final Data project;

  @override
  State<_Project> createState() => _ProjectState();
}

class _ProjectState extends State<_Project> {
  final text = TextEditingController();
  final search = FocusNode();
  final opened = LinkedHashMap<int, Future<Data>>();
  late Data project = widget.project;
  late Data? plan = project['adaptive'];
  String? selectedRegistration, problem, notice;
  bool busy = false;
  int? selected;
  final collapsed = <String>{};
  final scopeExpansion = <String, bool>{};

  @override
  void dispose() {
    text.dispose();
    search.dispose();
    super.dispose();
  }

  Future<Data> preview(int id) {
    if (opened.length >= 12 && !opened.containsKey(id))
      opened.remove(opened.keys.first);
    return opened.putIfAbsent(
      id,
      () => widget.request({'op': 'open', 'target': id}),
    );
  }

  void reset(Data catalog, Data? view) {
    project = catalog;
    plan = view;
    selected = null;
    collapsed.clear();
    text.clear();
    selectedRegistration = null;
    problem = notice = null;
    opened.clear();
  }

  Future<Data> scope(Data catalog, String path) async {
    final current = catalog['adaptive'];
    if (current?['scope'] == path) return current;
    final reply = await widget.request({
      'op': 'adaptive_scope',
      'scope': path,
      if (current?['scope_revision'] != null)
        'scope_revision': current['scope_revision'],
    });
    return reply['adaptive'] as Data;
  }

  Future<void> visit(String path) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final next = await scope(project, path);
      if (mounted) reset(project, next);
    } catch (e) {
      problem = _failure(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> refresh({bool saved = false}) async {
    if (busy) return;
    final previous = plan?['scope'];
    setState(() {
      busy = true;
      problem = null;
      notice = null;
    });
    try {
      final next = await widget.request({'op': 'rescan'});
      if (!mounted) return;
      scopeExpansion.clear();
      reset(next, next['adaptive']);
      if (previous != null &&
          previous != plan?['scope'] &&
          _items(plan?['scopes']).any((s) => s['scope'] == previous)) {
        plan = await scope(next, previous);
      }
      notice = saved
          ? 'Layout saved in hug.layout.toml.'
          : 'Project refreshed.';
    } catch (e) {
      // A reload failure does not undo or replay an acknowledged write.
      problem = (saved ? 'Layout saved. Refresh failed. ' : '') + _failure(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> arrange({bool history = false}) async {
    if (busy) return;
    final written = await _arrange(context, widget.request, plan!, history);
    if (mounted && written) await refresh(saved: true);
  }

  Future<void> designEntry(Data entry, {bool whole = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = null;
    });
    int? chosen;
    try {
      final file = _file(entry);
      final key = _key(entry);
      final next = plan?['visual']?['scope'] == file
          ? plan!
          : await scope(project, file);
      if (!mounted) return;
      if (!canDesign(next) ||
          next['visual']['scope'] != file ||
          next['visual']['tools']?[key]?['target'] != entry['target']) {
        throw FormatException(
          next['visual_warning'] ?? 'No matching module canvas. Refresh the project and check its registrations.',
        );
      }
      chosen = await designModule(
        context,
        widget.request,
        next,
        tool: whole ? null : key,
      );
    } catch (e) {
      problem = _failure(e);
      return;
    } finally {
      if (mounted) setState(() => busy = false);
    }
    if (!mounted) return;
    if (chosen == null) {
      await refresh();
    } else {
      Navigator.pop(context, chosen);
    }
  }

  void choose(Data entry) {
    if (!busy) Navigator.pop(context, entry['target'] as int);
  }

  @override
  Widget build(BuildContext context) {
    if (project['deferred'] == true) {
      return _Tree(widget.request, project, (catalog, message) {
        setState(() {
          reset(catalog, catalog['adaptive']);
          problem = message;
        });
      });
    }
    if ((project['recovery'] as List?)?.isNotEmpty == true) {
      return Scaffold(
        appBar: AppBar(title: const Text('Review interrupted changes')),
        body: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            const _Notice(
              'Inspect the recovery files and check the saved project before continuing. Refresh once resolved.',
              error: true,
            ),
            if (problem != null) _Notice(problem!, error: true),
            OutlinedButton(
              onPressed: busy ? null : () => refresh(),
              child: const Text('Refresh project'),
            ),
          ],
        ),
      );
    }
    final targets = {
      for (final t in _items(project['targets']))
        if (t['removed'] != true) t['target'] as int: t,
    };
    final entries = plan == null
        ? targets.values.toList()
        : _items(plan!['entries']);
    final current = plan?['scope'] as String? ?? 'project';
    final scopes = _items(project['adaptive']?['scopes']);
    final canvases = <String>{
      if (canDesign(plan)) plan!['visual']['scope'],
      for (final s in scopes)
        if (s['kind'] == 'module') s['scope'],
    };
    for (final t in targets.values) {
      if (_strings(t['surfaces']).isNotEmpty) canvases.remove(_file(t));
    }
    final stale = entries.any((item) {
      final target = targets[item['target']];
      return target == null || _key(target) != _key(item);
    });
    final surfaces = <String>{
      for (final item in entries)
        ..._strings(targets[item['target']]?['surfaces']),
    };
    final terms = text.text.trim();
    final members = plan?['visual']?['design']?['members'];
    final included = members == null ? null : _strings(members).toSet();
    final visible = _visible(plan, entries)
        .where(
          (entry) =>
              included == null ||
              entry['eligible'] != true ||
              included.contains(_key(entry)),
        )
        .toList();
    final blank = project['can_create'] == true && targets.isEmpty;
    final shown = visible.where((item) {
      final registrations = _strings(targets[item['target']]?['surfaces']);
      return _registered(selectedRegistration, registrations) &&
          _match(terms, [
            item['file'],
            item['name'],
            item['signature'],
            item['doc'],
            item['group'],
            ...registrations,
          ]);
    }).toList();
    final forms = shown.where((e) => e['eligible'] == true).toList();
    final others = shown.where((e) => e['eligible'] != true).toList();
    final sidebar = plan?['layout'] == 'sidebar';
    final run = plan?['run_scope'];
    final package = targets.isEmpty
        ? null
        : _browserScope(project, current, scopes);
    final label = plan?['history'];
    final locked = busy || stale;
    final path = <String, String>{
      if (scopes.any((s) => s['scope'] == 'project')) 'project': 'Project',
      for (final s in scopes)
        if (s['scope'] != 'project' &&
            (s['scope'] == current ||
                _scopeName(current).startsWith("${_scopeName(s['scope'])}/")))
          s['scope']: _scopeName(s['scope']).split('/').last,
    };
    final children = scopes.where((s) {
      final id = s['scope'] as String;
      if (current == id || id == 'project') return false;
      final prefix = current == 'project' ? '' : '${_scopeName(current)}/';
      return id.startsWith(prefix) &&
          !id.substring(prefix.length).contains('/') &&
          _match(terms, [id]);
    }).toList();
    final showScopes =
        scopeExpansion[current] ??
        (children.length <= 5 && children.length > 1);
    return _shortcuts(
      search,
      Scaffold(
        appBar: AppBar(
          title: const Text('Project overview'),
          actions: [
            if (!blank && project['can_create'] == true)
              IconButton(
                tooltip: 'Sketch a layout',
                icon: const Icon(Icons.draw_outlined),
                onPressed: locked
                    ? null
                    : () async {
                        final id = await designModule(
                          context,
                          widget.request,
                          blankPlan(project),
                        );
                        if (!context.mounted) return;
                        if (id == null) {
                          await refresh();
                        } else {
                          Navigator.pop(context, id);
                        }
                      },
              ),
            if (canDesign(plan) || blank)
              TextButton.icon(
                icon: const Icon(Icons.dashboard_outlined),
                label: Text(blank ? 'Blank canvas' : 'Canvas'),
                onPressed: locked
                    ? null
                    : () async {
                        final id = await designModule(
                          context,
                          widget.request,
                          blank ? blankPlan(project) : plan!,
                        );
                        if (!context.mounted) return;
                        if (id != null) {
                          Navigator.pop(context, id);
                        } else {
                          await refresh();
                        }
                      },
              ),
            IconButton(
              tooltip: 'Refresh project',
              onPressed: busy ? null : () => refresh(),
              icon: const Icon(Icons.refresh),
            ),
          ],
        ),
        body: SafeArea(
          child: LayoutBuilder(
            builder: (context, box) {
              final wide = box.maxWidth >= 860;
              final header = Padding(
                padding: const EdgeInsets.fromLTRB(16, 6, 16, 10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 10,
                  children: [
                    if (busy) const LinearProgressIndicator(),
                    if (path.isNotEmpty) _trail(path, busy ? null : visit),
                    _Search(
                      text,
                      search,
                      () => setState(() {}),
                      hint: 'Search names, files and descriptions',
                    ),
                    if (surfaces.isNotEmpty)
                      _Registration(
                        surfaces,
                        selectedRegistration,
                        (value) => setState(() => selectedRegistration = value),
                      ),
                    if (stale)
                      const _Notice(
                        'The project changed. Refresh before selecting a tool.',
                        error: true,
                      ),
                    if (problem != null) _Notice(problem!, error: true),
                    if (notice != null) _Notice(notice!),
                    if (plan?['visual_warning'] != null)
                      _Notice(plan!['visual_warning'], error: true),
                    if (plan?['warning'] != null)
                      _Notice(plan!['warning'], error: true),
                    if (plan != null)
                      Text(
                        _reason(plan!),
                        style: Theme.of(context).textTheme.bodyMedium,
                      ),
                    if (!locked)
                      Wrap(
                        spacing: 10,
                        runSpacing: 6,
                        children: [
                          if (plan?['editable'] == true ||
                              plan?['module_selection'] != null)
                            OutlinedButton.icon(
                              onPressed: arrange,
                              icon: const Icon(
                                Icons.dashboard_customize_outlined,
                              ),
                              label: const Text('Edit layout'),
                            ),
                          if (label != null)
                            TextButton.icon(
                              onPressed: () => arrange(history: true),
                              icon: Icon(
                                label == 'undo' ? Icons.undo : Icons.redo,
                              ),
                              label: Text(
                                label == 'undo' ? 'Review undo' : 'Review redo',
                              ),
                            ),
                          if (run is String)
                            LaunchActions.module(
                              key: ValueKey(run),
                              call: widget.request,
                              scope: run,
                              visualRevision: plan?['visual']?['revision'],
                              functions: [
                                for (final e in visible)
                                  if (e['eligible'] == true)
                                    e['name'] as String,
                              ],
                            ),
                          if (package != null)
                            LaunchActions.project(
                              key: ValueKey(('picker', package)),
                              call: widget.request,
                              package: package,
                              alongsideModule: run is String,
                            )
                          else if (run is! String)
                            LaunchActions.status(call: widget.request),
                        ],
                      ),
                    if (children.isNotEmpty)
                      Semantics(
                        expanded: showScopes,
                        child: ListTile(
                          contentPadding: EdgeInsets.zero,
                          title: Text(
                            'Packages and modules (${children.length})',
                          ),
                          trailing: Icon(
                            showScopes ? Icons.expand_less : Icons.expand_more,
                          ),
                          onTap: () => setState(
                            () => scopeExpansion[current] = !showScopes,
                          ),
                        ),
                      ),
                    if (shown.isEmpty && children.isEmpty)
                      Text(
                        blank
                            ? 'Open a blank canvas or add a Python file and refresh.'
                            : terms.isNotEmpty || selectedRegistration != null
                            ? 'No matches. Try another name or registration.'
                            : included != null
                            ? 'No tools are visible. Open Canvas to change membership.'
                            : 'No visible functions here. Check module settings to restore hidden tools.',
                      ),
                  ],
                ),
              );
              Widget card(Data entry) => _Preview(
                key: ValueKey(_key(entry)),
                entry: entry,
                open: () => choose(entry),
                design: !locked && canvases.contains(_file(entry))
                    ? () => designEntry(entry)
                    : null,
                model: preview(entry['target']),
              );
              Widget row(Data item) {
                final buttons = _strings(targets[item['target']]?['surfaces']);
                final active = item['target'] == selected;
                final tool = item['eligible'] == true;
                return ListTile(
                  key: ValueKey(_key(item)),
                  leading: Icon(
                    buttons.contains('page') ? Icons.web : Icons.functions,
                  ),
                  title: Text(item['name']),
                  subtitle: Text(
                    [
                      item['file'],
                      if (buttons.isNotEmpty) buttons.join(', ').toUpperCase(),
                      if (item['reason'] != null) item['reason'],
                      if (tool && item['doc'] != '') item['doc'],
                    ].whereType<String>().join(' · '),
                  ),
                  selected: tool && active,
                  onTap: locked
                      ? null
                      : () {
                          if (tool) {
                            setState(
                              () => selected = active ? null : item['target'],
                            );
                          } else {
                            choose(item);
                          }
                        },
                  trailing: Icon(
                    tool
                        ? active
                              ? Icons.expand_less
                              : Icons.expand_more
                        : Icons.chevron_right,
                  ),
                );
              }

              final groups = <String?, List<Data>>{};
              for (final form in forms) {
                (groups[form['group']] ??= []).add(form);
              }
              final detail = sidebar && wide
                  ? forms.where((e) => e['target'] == selected).firstOrNull
                  : null;
              final area = CustomScrollView(
                key: PageStorageKey('overview:$current'),
                slivers: [
                  SliverToBoxAdapter(child: header),
                  if (showScopes)
                    SliverList.builder(
                      itemCount: children.length,
                      itemBuilder: (context, index) {
                        final child = children[index];
                        return ListTile(
                          leading: Icon(
                            child['kind'] == 'module'
                                ? Icons.description_outlined
                                : Icons.folder_open,
                          ),
                          title: Text(_scopeName(child['scope'])),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: busy ? null : () => visit(child['scope']),
                        );
                      },
                    ),
                  if (!stale)
                    for (final section in groups.entries) ...[
                      if (section.key != null)
                        SliverToBoxAdapter(
                          child: ListTile(
                            title: Text(
                              section.key!,
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                            trailing: Icon(
                              collapsed.contains(section.key)
                                  ? Icons.expand_more
                                  : Icons.expand_less,
                            ),
                            onTap: () => setState(() {
                              if (!collapsed.add(section.key!))
                                collapsed.remove(section.key);
                            }),
                          ),
                        ),
                      if (!collapsed.contains(section.key))
                        SliverList.builder(
                          itemCount:
                              !sidebar && wide && plan?['layout'] == 'grid'
                              ? (section.value.length + 1) ~/ 2
                              : section.value.length,
                          itemBuilder: (context, i) {
                            if (sidebar) {
                              final item = section.value[i];
                              return Column(
                                children: [
                                  row(item),
                                  if (!wide && selected == item['target'])
                                    card(item),
                                ],
                              );
                            }
                            if (!wide || plan?['layout'] != 'grid')
                              return card(section.value[i]);
                            return Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Expanded(child: card(section.value[2 * i])),
                                Expanded(
                                  child: 2 * i + 1 < section.value.length
                                      ? card(section.value[2 * i + 1])
                                      : const SizedBox.shrink(),
                                ),
                              ],
                            );
                          },
                        ),
                    ],
                  if (!stale && others.isNotEmpty)
                    SliverList.builder(
                      itemCount: others.length,
                      itemBuilder: (_, i) => row(others[i]),
                    ),
                  const SliverToBoxAdapter(child: SizedBox(height: 28)),
                ],
              );
              if (!wide || !sidebar) return area;
              return Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  SizedBox(width: 360, child: area),
                  const VerticalDivider(width: 1),
                  Expanded(
                    child: detail == null || stale
                        ? _Modules(
                            forms,
                            canvases,
                            locked
                                ? null
                                : (entry) => designEntry(entry, whole: true),
                          )
                        : SingleChildScrollView(child: card(detail)),
                  ),
                ],
              );
            },
          ),
        ),
      ),
    );
  }
}

class _Preview extends StatelessWidget {
  const _Preview({
    super.key,
    required this.entry,
    required this.open,
    required this.design,
    required this.model,
  });
  final Data entry;
  final VoidCallback open;
  final VoidCallback? design;
  final Future<Data> model;
  @override
  Widget build(BuildContext context) => Card(
    margin: const EdgeInsets.fromLTRB(12, 6, 12, 16),
    child: Padding(
      padding: const EdgeInsets.all(18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 14,
        children: [
          Text(_key(entry), style: Theme.of(context).textTheme.bodyMedium),
          FutureBuilder<Data>(
            future: model,
            builder: (context, snapshot) {
              if (snapshot.hasError)
                return _Notice(_failure(snapshot.error!), error: true);
              final doc = snapshot.data;
              if (snapshot.connectionState != ConnectionState.done ||
                  doc == null)
                return const LinearProgressIndicator();
              if (doc['name'] != entry['name'])
                return const _Notice(
                  'The function changed. Refresh the project.',
                  error: true,
                );
              try {
                return HugForm(
                  key: ObjectKey(doc),
                  form: projection(doc, doc['overrides']),
                  inert: true,
                  submit: (_) => throw StateError('A preview cannot submit.'),
                );
              } on FormatException catch (e) {
                return _Notice(e.message, error: true);
              }
            },
          ),
          const Text(previewNotice),
          Wrap(
            spacing: 8,
            children: [
              if (design != null)
                FilledButton.tonalIcon(
                  onPressed: design,
                  icon: const Icon(Icons.dashboard_outlined),
                  label: Text(
                    "Design ${entry['name']} in app",
                    semanticsLabel:
                        "Design ${entry['name']} in app · ${_file(entry)}",
                  ),
                ),
              TextButton(onPressed: open, child: Text("Edit ${entry['name']}")),
            ],
          ),
        ],
      ),
    ),
  );
}
