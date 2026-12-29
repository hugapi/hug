import 'package:flutter/foundation.dart' show kIsWeb;

import 'dart:convert' show base64Decode, jsonEncode;
import 'dart:ui' as ui;

import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:material_ui/material_ui.dart';

import 'app_link.dart' if (dart.library.js_interop) 'app_link_web.dart';
import 'controls.dart';
import 'visual_block.dart' show HugHeading, HugVisualBlock;
import 'visual_preview.dart' show VisualPreview, previewFilter;
import 'visual_style.dart' show VisualStyle;
import 'explorer.dart' show explore;
import 'launch_actions.dart';
import 'projection.dart';
import 'storage_inspector.dart';
import 'data_model.dart';

part 'page_canvas.dart';
part 'page_comparison.dart';
part 'page_components.dart';
part 'page_connections.dart';
part 'page_copy.dart';
part 'page_events.dart';
part 'page_filters.dart';
part 'page_form_focus.dart';
part 'page_image.dart';
part 'page_routes.dart';
part 'page_row.dart';
part 'page_settings.dart';
part 'page_sketch_links.dart';
part 'page_section.dart';
part 'page_styles.dart';
part 'page_website.dart';

/// Requests use the same unwrapped Rust replies as the form editor.
/// A true result tells the caller to refresh its target catalog.
Future<bool?> editPages(
  BuildContext context,
  Request request,
  Data project, {
  int? target,
  ValueChanged<int>? onSelected,
  Data? sketchRoot,
  Data? promotion,
}) => Navigator.of(context).push<bool>(
  MaterialPageRoute(
    fullscreenDialog: true,
    builder: (_) =>
        _Pages(request, project, target, onSelected, sketchRoot, promotion),
  ),
);

List<Data> _items(dynamic value) => (value as List? ?? const []).cast<Data>();
List<String> _names(dynamic value) =>
    (value as List? ?? const []).cast<String>();
String _title(Data source) => '${source['name']} · ${source['file']}';
String _filename(String path) => path.split('/').last;
Data _source(Data source) => {
  'name': source['name'],
  'path': _filename(source['file']),
};
String? _property(Data node, String key) => node['properties']?[key]?['value'];
String _address(List<int> path) => [0, ...path].join('.');
bool _group(Data node) => const ['column', 'row'].contains(node['kind']);
typedef _Layer = ({Data node, List<int> path});
Iterable<_Layer> _layers(Data node, [List<int> path = const []]) sync* {
  yield (node: node, path: path);
  for (final (i, child) in _items(node['children']).indexed) {
    yield* _layers(child, [...path, i]);
  }
}

class _Pages extends StatefulWidget {
  const _Pages(
    this.request,
    this.project,
    this.target,
    this.onSelected,
    this.sketchRoot,
    this.promotion,
  );
  final Request request;
  final Data project;
  final int? target;
  final Data? sketchRoot, promotion;
  final ValueChanged<int>? onSelected;

  @override
  State<_Pages> createState() => _PagesState();
}

class _PagesState extends State<_Pages> {
  final scroll = ScrollController();
  late int? selected = widget.target;
  late Data catalog = widget.project;
  // Keep the sketch across retries, but never seed another new page with it.
  late Data? pendingSketch = widget.sketchRoot;
  Data? opened;
  _PageConnections? connections;
  _Draft? draft;
  bool busy = true, wrote = false;
  String? problem, notice;
  // Keep just the current inverse. Its digest is issued anew on every review.
  Data? inverse;
  // Browsing is reversible. Show history on return to the original page,
  // until a successful write replaces it. The host rechecks the saved bytes.
  int? inverseTarget;
  bool get canReverse => inverse != null && inverseTarget == selected;
  bool redo = false;

  @override
  void initState() {
    super.initState();
    _load(selected, creating: selected == null && canCreate);
  }

  @override
  void dispose() {
    scroll.dispose();
    super.dispose();
  }

  bool get canCreate => widget.project['can_create'] == true;
  List<Data> get targets => _items(catalog['targets']);
  List<Data> get pages =>
      targets.where((t) => _names(t['surfaces']).contains('page')).toList();

  void _top() {
    if (scroll.hasClients) scroll.jumpTo(0);
  }

  Future<void> _load(
    int? target, {
    bool creating = false,
    bool fromProject = false,
  }) async {
    setState(() {
      draft = null;
      selected = target;
      if (target != null) pendingSketch = null;
      opened = null;
      connections = null;
      problem = null;
      busy = true;
    });
    _top();
    try {
      final data = await widget.request({'op': 'actors'});
      if (!mounted) return;
      if (_items(data['recovery']).isNotEmpty) {
        throw const FormatException('Finish recovery before editing pages.');
      }
      catalog = data;
      if (target != null) {
        // Project can refresh its catalog. Only hand off a stable ID still
        // present as a plain function in this launch's refreshed scope.
        if (fromProject &&
            targets.any(
              (item) =>
                  item['target'] == target &&
                  item['removed'] != true &&
                  _names(item['surfaces']).isEmpty,
            )) {
          widget.onSelected!(target);
          Navigator.pop(context, wrote);
          return;
        }
        if (!pages.any((t) => t['target'] == target)) {
          throw const FormatException(
            'This page is no longer visible. Check the file and reopen it.',
          );
        }
        final doc = await widget.request({'op': 'open', 'target': target});
        if (!mounted) return;
        if (doc['page']?['root'] is! Data || doc['revision'] is! String) {
          throw FormatException(
            doc['source_only'] ??
                'Open a literal page in Python to inspect this layout.',
          );
        }
        connections = _PageConnections(doc);
        opened = doc;
      } else if (creating && canCreate) {
        draft = _Draft(
          'create',
          catalog,
          sketchRoot: pendingSketch,
          promotion: pendingSketch == null ? null : widget.promotion,
        );
      }
    } catch (e) {
      problem = _message(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String _message(Object e) => e is FormatException
      ? e.message
      : 'Studio could not confirm this operation. Check your files before retrying.';

  Future<bool> _leaveDraft() async {
    if (busy) return false;
    if (draft?.changed != true) return true;
    return await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Discard these page changes?'),
            content: const Text('Your unsaved choices will be lost.'),
            actions: [
              TextButton(
                autofocus: true,
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Keep editing'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Discard'),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _leave() async {
    if (!await _leaveDraft() || !mounted) return;
    if (draft != null && opened != null) {
      setState(() {
        draft = null;
        problem = null;
      });
      _top();
    } else {
      if (opened != null && selected != null)
        widget.onSelected?.call(selected!);
      Navigator.pop(context, wrote);
    }
  }

  Future<void> _project() async {
    if (!await _leaveDraft() || !mounted) return;
    final choice = await explore(context, widget.request, catalog);
    if (!mounted) return;
    final target = choice ?? selected;
    await _load(
      target,
      creating: target == null && canCreate,
      fromProject: choice != null,
    );
  }

  Widget _navigation() {
    final picker = _pick<int>('Open page', selected, {
      for (final page in pages) page['target']: _title(page),
    }, (id) => _switch(id));
    if (widget.onSelected == null ||
        !targets.any(
          (item) => item['removed'] != true && _names(item['surfaces']).isEmpty,
        )) {
      return picker;
    }
    final project = OutlinedButton.icon(
      onPressed: busy ? null : _project,
      icon: const Icon(Icons.account_tree_outlined),
      label: const Text('Project'),
    );
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth < 460 ||
            MediaQuery.textScalerOf(context).scale(14) > 21) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [picker, project],
          );
        }
        return Row(
          spacing: 12,
          children: [
            Expanded(child: picker),
            project,
          ],
        );
      },
    );
  }

  Future<void> _switch(int? target) async {
    if (!await _leaveDraft() || !mounted) return;
    notice = null;
    await _load(target, creating: target == null);
  }

  Future<void> _follow(_Visit visit) async {
    if (busy || draft != null) return;
    notice = null;
    await _load(visit.target);
    if (!mounted || opened == null || selected != visit.target) return;
    final doc = opened!;
    final path = visit.node;
    final links = connections!;
    if (!visit.matches(doc, pages)) {
      setState(
        () => problem =
            'The page connection changed on disk. Check the reopened page.',
      );
      return;
    }
    if (path == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && connections == links && draft == null) links.focus(path);
    });
  }

  void _edit(
    String action,
    _Layer layer, {
    int? gap,
    String? sourceForm,
    Data? function,
  }) {
    if (busy || draft != null) return;
    setState(() {
      problem = notice = null;
      draft = _Draft(
        action == 'placement_style' ? 'page_style' : action,
        catalog,
        placement: action == 'placement_style'
            ? _placementKey(opened!, layer)
            : null,
        doc: opened,
        layer: layer,
        gap: gap,
        function: function,
        sourceForm: sourceForm,
      );
    });
    _top();
  }

  Future<void> _previewWebsite(_Draft draft) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = notice = null;
    });
    try {
      final result = await widget.request({
        ...draft.command(selected),
        'mode': 'preview',
      });
      if (!mounted) return;
      setState(() => busy = false);
      await _showWebsite(context, result);
    } catch (e) {
      if (!mounted) return;
      problem = _message(e);
      _top();
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _submit({bool reversing = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = notice = null;
    });
    final current = draft;
    var writing = false;
    try {
      final command = reversing ? inverse! : current!.command(selected);
      final op = command['op'];
      final planned = const ['create', 'manage', 'website'].contains(op);
      final review = await widget.request({
        ...command,
        if (planned) 'mode': 'review',
      });
      if (!mounted) return;
      final diff = review['diff'], digest = review['digest'];
      if (diff is! String ||
          diff.trim().isEmpty ||
          digest is! String ||
          digest.isEmpty ||
          _names(review['review']).isEmpty) {
        throw const FormatException(
          'No verified change to save. Check the choices and review again.',
        );
      }
      setState(() => busy = false);
      final approved = await showDialog<bool>(
        context: context,
        barrierDismissible: false,
        builder: (_) => _Review(
          review,
          opened,
          op,
          reversing ? (redo ? 'Redo' : 'Undo') : current!.title,
        ),
      );
      if (approved != true || !mounted) return;
      setState(() => busy = true);
      writing = true;
      final result = await widget.request({
        ...command,
        if (planned) 'mode': 'save',
        'digest': digest,
        if (op != 'history') 'acknowledged': true,
      });
      if (!mounted) return;
      wrote = true;
      final styles = op == 'page_style' || op == 'page_style_undo';
      final target = styles
          ? (result['saved'] == true ? selected : null)
          : result['target'];
      inverse = null;
      if (target is! int || target < 0) {
        throw const FormatException(
          'Could not confirm the saved page. Reopen the project before another change.',
        );
      }
      redo = reversing && !redo;
      if (styles) {
        if (result['reverse'] is! String || result['reverse'].isEmpty) {
          throw const FormatException(
            'Reopen the saved page before editing again.',
          );
        }
        inverse = {
          'op': 'page_style_undo',
          'target': target,
          'reverse': result['reverse'],
        };
      } else if (op == 'create' || op == 'history') {
        inverse = {'op': 'history', 'target': target};
      } else if ((op == 'website' || op == 'websiteundo') &&
          result['reverse'] is String) {
        inverse = {
          'op': 'websiteundo',
          'target': target,
          'token': result['reverse'],
        };
        redo = result['redo'] == true;
      } else if (result['reverse'] is String && result['reverse'].isNotEmpty) {
        inverse = {'op': 'reverse', 'token': result['reverse']};
        redo = result['redo'] == true;
      }
      final removed = result['removed'] == true;
      notice = removed
          ? 'Removed the page file.'
          : (result['warning'] ?? 'Saved. Reopened the page from disk.');
      inverseTarget = removed ? null : target;
      await _load(removed ? null : target);
    } catch (e) {
      if (!mounted) return;
      problem = _message(e);
      if (writing) problem = '$problem Check the files before another save.';
      _top();
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final edit = draft, doc = opened;
    final launchDoc = doc == null
        ? null
        : {
            ...doc,
            'file': pages
                .where((p) => p['target'] == selected && p['removed'] != true)
                .firstOrNull?['file'],
          };
    final back = edit != null && doc != null;
    final backLabel = back ? 'Back to page' : 'Close pages';
    final title = edit?.title ?? doc?['name'] ?? 'Pages';
    return PopScope<bool>(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _leave();
      },
      child: Scaffold(
        appBar: AppBar(
          leading: IconButton(
            onPressed: busy ? null : _leave,
            icon: Icon(
              back ? Icons.arrow_back : Icons.close,
              semanticLabel: kIsWeb ? null : backLabel,
            ),
            tooltip: backLabel,
          ),
          title: Text(title, overflow: TextOverflow.ellipsis),
          actions: [
            if (canReverse && edit == null)
              TextButton.icon(
                onPressed: busy ? null : () => _submit(reversing: true),
                label: Text(redo ? 'Redo' : 'Undo'),
                icon: Icon(redo ? Icons.redo : Icons.undo),
              ),
            IconButton(
              tooltip: 'Reload from disk',
              onPressed: busy ? null : () => _switch(selected),
              icon: const Icon(
                Icons.refresh,
                semanticLabel: kIsWeb ? null : 'Reload from disk',
              ),
            ),
          ],
        ),
        bottomNavigationBar: edit == null
            ? null
            : SafeArea(
                minimum: const EdgeInsets.all(12),
                child: Wrap(
                  alignment: WrapAlignment.end,
                  spacing: 8,
                  children: [
                    TextButton(
                      onPressed: busy ? null : _leave,
                      child: const Text('Cancel'),
                    ),
                    if (edit.kind == 'website')
                      TextButton.icon(
                        onPressed: busy ? null : () => _previewWebsite(edit),
                        icon: const Icon(Icons.open_in_browser),
                        label: const Text('Preview HTML'),
                      ),
                    FilledButton.icon(
                      onPressed: busy ? null : () => _submit(),
                      icon: const Icon(Icons.difference_outlined),
                      label: Text(switch (edit.kind) {
                        'page_style' => 'Review styles',
                        'reset_result' => 'Review reset',
                        'website' => 'Review CSS',
                        _ => 'Review Python',
                      }),
                    ),
                  ],
                ),
              ),
        body: SafeArea(
          child: Column(
            children: [
              if (busy) const LinearProgressIndicator(),
              Expanded(
                child: AbsorbPointer(
                  absorbing: busy,
                  child: ExcludeFocus(
                    excluding: busy,
                    child: SingleChildScrollView(
                      controller: scroll,
                      padding: const EdgeInsets.all(16),
                      child: Center(
                        child: ConstrainedBox(
                          constraints: const BoxConstraints(maxWidth: 1024),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              if (problem != null)
                                _banner(problem!, error: true),
                              if (notice != null) _banner(notice!),
                              if (edit == null || selected == null) ...[
                                if (pages.isNotEmpty) _navigation(),
                                if (canCreate && edit == null)
                                  Align(
                                    alignment: Alignment.centerLeft,
                                    child: TextButton.icon(
                                      onPressed: () => _switch(null),
                                      icon: const Icon(Icons.add),
                                      label: const Text('New page'),
                                    ),
                                  ),
                              ],
                              if (edit != null)
                                _Editor(
                                  key: ObjectKey(edit),
                                  draft: edit,
                                  previewImage:
                                      edit.kind == 'set_image' &&
                                          doc?['local_png_preview'] == true
                                      ? () => widget.request({
                                          'op': 'image_preview',
                                          'target': selected,
                                          'revision': doc!['revision'],
                                          'path': edit.path,
                                        })
                                      : null,
                                )
                              else if (doc != null) ...[
                                _Canvas(
                                  doc,
                                  catalog: catalog,
                                  connections: connections,
                                  routes: _PageRoutes(
                                    doc,
                                    pages,
                                    selected,
                                    _follow,
                                    widget.request,
                                  ),
                                  edit: _edit,
                                  run: (path) => LaunchActions(
                                    call: widget.request,
                                    target: selected,
                                    document: launchDoc,
                                    busy: busy,
                                    focusNode: path,
                                  ),
                                ),
                              ] else if (!busy &&
                                  problem == null &&
                                  pages.isEmpty)
                                const Text(
                                  'Open a project folder to create a page.',
                                ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Review extends StatefulWidget {
  const _Review(this.review, this.current, this.op, this.title);
  final Data review;
  final Data? current;
  final String op, title;
  @override
  State<_Review> createState() => _ReviewState();
}

class _ReviewState extends State<_Review> {
  bool checked = false;
  @override
  Widget build(BuildContext context) {
    final data = widget.review;
    final website = widget.op == 'website' || widget.op == 'websiteundo';
    final styles = widget.op == 'page_style' || widget.op == 'page_style_undo';
    final settings = styles
        ? 'hug.layout.toml'
        : data['settings'] ?? widget.current?['settings'];
    return Dialog.fullscreen(
      child: Scaffold(
        appBar: AppBar(
          title: Text(
            styles
                ? 'Review page styles'
                : website
                ? 'Review website CSS'
                : 'Review Python',
          ),
          leading: IconButton(
            tooltip: 'Back to choices',
            icon: const Icon(
              Icons.arrow_back,
              semanticLabel: kIsWeb ? null : 'Back to choices',
            ),
            onPressed: () => Navigator.pop(context, false),
          ),
        ),
        bottomNavigationBar: SafeArea(
          minimum: const EdgeInsets.all(12),
          child: Wrap(
            alignment: WrapAlignment.end,
            spacing: 8,
            children: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Back'),
              ),
              FilledButton(
                onPressed: checked ? () => Navigator.pop(context, true) : null,
                child: const Text('Save changes'),
              ),
            ],
          ),
        ),
        body: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 920),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _heading('${widget.title} · $settings'),
                    if (website) ..._websiteReview(data),
                    for (final item in _names(data['review']))
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(item),
                      ),
                    for (final file
                        in _items(data['files']).isEmpty
                            ? [
                                <String, dynamic>{
                                  'path': settings,
                                  'diff': data['diff'],
                                },
                              ]
                            : _items(data['files'])) ...[
                      _heading(file['path']),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(14),
                        color: const Color(0xff162e43),
                        child: SelectableText(
                          file['diff'],
                          semanticsLabel: file['diff'],
                          textDirection: TextDirection.ltr,
                          style: const TextStyle(
                            fontFamily: 'monospace',
                            color: Colors.white,
                            height: 1.45,
                          ),
                        ),
                      ),
                    ],
                    for (final preview in [
                      if (widget.op == 'create' &&
                          _items(data['pages']).isNotEmpty)
                        for (final page in _items(data['pages']))
                          <String, dynamic>{...data, 'page': page}
                      else
                        data,
                      ..._items(data['affected']),
                    ])
                      if (preview['page']?['root'] != null)
                        ExpansionTile(
                          title: Text('Preview ${preview['page']['name']}'),
                          children: [_Canvas(preview)],
                        ),
                    CheckboxListTile(
                      controlAffinity: ListTileControlAffinity.leading,
                      title: Text(
                        styles
                            ? 'I reviewed the page styles and affected previews.'
                            : website
                            ? 'I reviewed the CSS, affected pages and resource loads.'
                            : 'I reviewed the Python, access and effects.',
                      ),
                      value: checked,
                      onChanged: (v) => setState(() => checked = v == true),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

Widget _heading(String text) => Padding(
  padding: const EdgeInsets.only(top: 16, bottom: 8),
  child: Semantics(
    header: true,
    child: Text(
      text,
      style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w600),
    ),
  ),
);

Widget _banner(String message, {bool error = false}) => Semantics(
  liveRegion: true,
  child: Container(
    padding: const EdgeInsets.all(12),
    margin: const EdgeInsets.only(bottom: 12),
    color: error ? const Color(0xffffeae6) : const Color(0xffe2effd),
    child: Text(
      message,
      style: TextStyle(
        color: error ? const Color(0xff8a230e) : const Color(0xff173f67),
      ),
    ),
  ),
);

Widget _pick<T>(
  String label,
  T? value,
  Map<T, String> choices,
  ValueChanged<T> change,
) => Padding(
  padding: const EdgeInsets.symmetric(vertical: 8),
  child: DropdownButtonFormField<T>(
    key: ValueKey((label, value)),
    isExpanded: true,
    initialValue: choices.containsKey(value) ? value : null,
    decoration: InputDecoration(labelText: label),
    items: [
      for (final entry in choices.entries)
        DropdownMenuItem<T>(
          value: entry.key,
          child: Text(entry.value, overflow: TextOverflow.ellipsis),
        ),
    ],
    onChanged: choices.isEmpty
        ? null
        : (v) {
            if (v != null) change(v);
          },
  ),
);
