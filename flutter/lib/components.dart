import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import 'controls.dart' show HugForm;

typedef Projection = Map<String, dynamic>;
typedef ComponentFactory = Widget Function(
  Projection values,
  List<Widget> children,
  void Function(Projection)? change,
);

/// Embed inside a Scaffold. Transport and installed factories belong to the host.
class HugView extends StatefulWidget {
  const HugView({
    super.key,
    required this.root,
    required this.request,
    this.factories = const {},
  });
  final Projection root;
  final Future<Projection> Function(Projection) request;
  final Map<String, ComponentFactory> factories;
  @override
  State<HugView> createState() => _HugViewState();
}

class _HugViewState extends State<HugView> {
  late Projection root = widget.root;
  Future<void> tail = Future.value();
  String? failure;
  String? correction;

  bool supported(Projection view) =>
      view['version'] == 1 || view['version'] == 2;
  // Forms can move between different parents when a grid reflows.
  final formKeys = <(String, int), GlobalKey>{};
  static const denied = 'Change rejected. Copy your draft and reopen the app.';
  final shortcuts = <String, String>{};
  final buttons = <String, (Projection, Widget)>{};
  final enabled = <String, int>{};
  int epoch = 0;

  Future<Projection> change(
    String id,
    int? binding, [
    Projection payload = const {},
  ]) {
    final current = epoch;
    const stale = <String, dynamic>{
      'error': 'The form changed. Check before submitting again.',
    };
    final reply = tail.then<Projection>((_) async {
      if (!mounted ||
          current != epoch ||
          failure != null ||
          binding == null ||
          enabled[id] != binding) {
        return stale;
      }
      try {
        final result = await widget.request({
          'action': 'change',
          'id': id,
          'revision': root['revision'],
          'session': root['session'],
          'payload': payload,
        });
        if (!mounted || current != epoch) return stale;
        if (result['denied'] == true) {
          setState(() => correction = denied);
          return {'error': denied};
        }
        if (result['completed'] == true) {
          setState(
            () => failure = 'Action completed, but the view could not refresh. Reopen to check.',
          );
          return stale;
        }
        final next = result['root'] as Projection;
        if (!supported(next) ||
            next['session'] != root['session'] ||
            next['revision'] != root['revision'] + 1) {
          throw StateError('Stale reply');
        }
        setState(() {
          correction = result['correction'];
          root = next;
          index(root['tree']);
          buttons.removeWhere((id, _) => !enabled.containsKey(id));
        });
        return result['form'] ?? <String, dynamic>{};
      } catch (_) {
        if (mounted && current == epoch) {
          setState(
            () => failure =
                'Update unconfirmed. Check the outcome before reopening.',
          );
        }
        return stale;
      }
    });
    tail = reply.then<void>((_) {});
    return reply;
  }

  void index(Projection node) {
    if (identical(node, root['tree'])) {
      enabled.clear();
      shortcuts.clear();
    }
    if (node['enabled'] == true) {
      enabled[node['key']] = node['binding'] ?? root['revision'];
      for (final name in node['shortcuts']) {
        shortcuts[name.toLowerCase()] = node['key'];
      }
    }
    for (final child in node['children']) {
      index(child);
    }
    if (identical(node, root['tree'])) {
      formKeys.removeWhere((key, _) => enabled[key.$1] != key.$2);
    }
  }

  @override
  void initState() {
    super.initState();
    if (supported(root)) index(root['tree']);
  }

  @override
  void didUpdateWidget(HugView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (identical(widget.root, oldWidget.root)) return;
    if (widget.root['session'] == root['session']) {
      if (supported(widget.root) &&
          supported(root) &&
          widget.root['revision'] <= root['revision']) {
        return;
      }
    } else {
      formKeys.clear();
      retire(oldWidget);
    }
    epoch++;
    tail = Future.value();
    failure = null;
    correction = null;
    buttons.clear();
    root = widget.root;
    if (supported(root)) index(root['tree']);
  }

  void retire(HugView owner) {
    if (supported(root)) {
      unawaited(
        owner
            .request({'action': 'dispose', 'session': root['session']})
            .catchError((Object _) => <String, dynamic>{}),
      );
    }
  }

  @override
  void dispose() {
    retire(widget);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (!supported(root)) {
      return const Text('Install matching Hug component clients.');
    }
    if (failure != null) return Text(failure!);
    return Focus(
      autofocus: true,
      onKeyEvent: (node, event) {
        final keyboard = HardwareKeyboard.instance;
        if (event is KeyRepeatEvent) return KeyEventResult.ignored;
        final focus = FocusManager.instance.primaryFocus;
        final editing =
            focus?.context?.findAncestorWidgetOfExactType<EditableText>() !=
            null;
        if (editing ||
            (focus != null &&
                focus != node &&
                (event.logicalKey == LogicalKeyboardKey.enter ||
                    event.logicalKey == LogicalKeyboardKey.numpadEnter ||
                    event.logicalKey == LogicalKeyboardKey.space))) {
          return KeyEventResult.ignored;
        }

        if (event is KeyUpEvent ||
            keyboard.isAltPressed ||
            keyboard.isMetaPressed ||
            keyboard.isControlPressed) {
          return KeyEventResult.ignored;
        }
        final name = event.logicalKey.keyLabel.toLowerCase();
        final id =
            shortcuts[event.character?.toLowerCase()] ??
            shortcuts[name] ??
            shortcuts[name.replaceFirst('numpad ', '')];
        if (id == null) return KeyEventResult.ignored;
        change(id, enabled[id]);
        return KeyEventResult.handled;
      },
      child: KeyedSubtree(
        key: ValueKey(root['session']),
        child: Center(
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (correction != null)
                  Semantics(liveRegion: true, child: Text(correction!)),
                KeyedSubtree(
                  key: const ValueKey('view'),
                  child: render(root['tree']),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget render(Projection node) {
    final Projection s = node['style'], p = node['props'];
    final String label = node['label'];
    final String? id = node['key'];
    final children = (node['children'] as List).cast<Projection>();
    final gap = s['gap'].toDouble() as double;
    Color? color(String key) => s[key] == null
        ? null
        : Color(0xff000000 | int.parse(s[key].substring(1), radix: 16));
    final text = TextStyle(
      color: color('color'),
      fontSize: s['size']?.toDouble(),
      fontWeight: s['bold'] ? FontWeight.w700 : FontWeight.w400,
    );
    final radius = BorderRadius.circular(s['radius'].toDouble());
    final align = switch (s['align']) {
      'start' => Alignment.centerLeft,
      'end' => Alignment.centerRight,
      _ => Alignment.center,
    };
    Widget row(List<Projection> items) => Row(
      spacing: gap,
      children: [
        for (final c in items)
          Expanded(flex: c['style']['flex'], child: render(c)),
      ],
    );
    Widget child;
    switch (node['kind']) {
      case 'row':
        child = row(children);
      case 'column':
        child = Column(
          mainAxisSize: MainAxisSize.min,
          spacing: gap,
          children: children.map(render).toList(),
        );
      case 'grid':
        final int count = p['columns'];
        child = Column(
          mainAxisSize: MainAxisSize.min,
          spacing: gap,
          children: [
            for (int i = 0; i < children.length; i += count)
              row(children.skip(i).take(count).toList()),
          ],
        );
      case 'checkbox':
        child = CheckboxListTile(
          value: p['checked'],
          controlAffinity: ListTileControlAffinity.leading,
          title: Text(label, style: text),
          onChanged: node['enabled']
              ? (checked) => change(id!, node['binding'], {'checked': checked})
              : null,
        );
      case 'form':
        child = HugForm(
          key: formKeys.putIfAbsent((
            id!,
            node['binding'] as int,
          ), () => GlobalKey()),
          form: p,
          submit: (values) => change(id, node['binding'], values),
        );
      case 'button':
        final old = buttons[id];
        if (old != null &&
            old.$1['label'] == label &&
            old.$1['binding'] == node['binding'] &&
            node['enabled'] &&
            mapEquals(old.$1['style'] as Projection, s)) {
          return old.$2;
        }
        child = FilledButton(
          onPressed: node['enabled']
              ? () => change(id!, node['binding'])
              : null,
          style:
              FilledButton.styleFrom(
                backgroundColor: color('background'),
                foregroundColor: color('color'),
                disabledBackgroundColor: color('disabled'),
                padding: EdgeInsets.zero,
                minimumSize: const Size(44, 44),
                shape: RoundedRectangleBorder(borderRadius: radius),
                textStyle: text,
              ).copyWith(
                overlayColor: WidgetStateProperty.resolveWith(
                  (states) => states.contains(WidgetState.pressed)
                      ? color('pressed') ?? Colors.black12
                      : null,
                ),
                side: WidgetStateProperty.resolveWith(
                  (states) => states.contains(WidgetState.focused)
                      ? BorderSide(
                          width: 3,
                          color: color('focus') ?? Colors.blue,
                        )
                      : null,
                ),
              ),
          child: Text(label),
        );
      case 'display':
        child = Semantics(liveRegion: true, child: Text(label, style: text));
      case 'clock':
        child = _Clock(elapsed: p['elapsed'], style: text);
      case 'custom':
        final targets = p['targets'] as List;
        final target = kIsWeb ? 'web' : defaultTargetPlatform.name;
        final factory = targets.contains('flutter') || targets.contains(target)
            ? widget.factories[p['name']]
            : null;
        child = factory == null
            ? Text(label)
            : factory(
                p['values'],
                children.map(render).toList(),
                node['enabled'] ? (v) => change(id!, node['binding'], v) : null,
              );
      default:
        child = const Text('Unsupported component. Update Hug.');
    }
    final button = node['kind'] == 'button';
    final result = Container(
      key: id == null ? null : ValueKey(id),
      constraints: BoxConstraints(
        maxWidth: s['width']?.toDouble() ?? double.infinity,
        minHeight: s['height']?.toDouble() ?? 0.0,
      ),
      decoration: button
          ? null
          : BoxDecoration(color: color('background'), borderRadius: radius),
      padding: EdgeInsets.all(s['padding'].toDouble()),
      child: button
          ? RepaintBoundary(
              child: SizedBox(width: double.infinity, child: child),
            )
          : Align(heightFactor: 1, alignment: align, child: child),
    );
    if (button && node["enabled"]) buttons[id!] = (node, result);
    return result;
  }
}

class _Clock extends StatefulWidget {
  const _Clock({required this.elapsed, required this.style});
  final int? elapsed;
  final TextStyle style;
  @override
  State<_Clock> createState() => _ClockState();
}

class _ClockState extends State<_Clock> {
  late final Timer timer;
  final watch = Stopwatch()..start();
  @override
  void initState() {
    super.initState();
    timer = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
  }

  @override
  void didUpdateWidget(_Clock old) {
    super.didUpdateWidget(old);
    if (old.elapsed != widget.elapsed) watch.reset();
  }

  @override
  void dispose() {
    timer.cancel();
    watch.stop();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final now = DateTime.now();
    final t = widget.elapsed == null
        ? Duration(hours: now.hour, minutes: now.minute, seconds: now.second)
        : Duration(seconds: widget.elapsed!) + watch.elapsed;
    final value = [
      t.inHours,
      t.inMinutes % 60,
      t.inSeconds % 60,
    ].map((n) => n.toString().padLeft(2, '0')).join(':');
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 180),
      child: Text(
        value,
        key: ValueKey(value),
        style: widget.style.copyWith(
          fontFeatures: [const FontFeature.tabularFigures()],
        ),
      ),
    );
  }
}
