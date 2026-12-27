import 'dart:ui' show Tristate;

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/controls.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:material_ui/material_ui.dart';

List<Data> _activities() => [
  {'kind': 'heading', 'id': 'title', 'text': 'Activity log'},
  {'kind': 'text', 'id': 'intro', 'text': 'Add a note to this log.'},
  {
    'kind': 'tool',
    'target': 'board.py:create',
    'id': 'writer',
    'form': {
      'id': 'board.py:create',
      'title': 'New activity',
      'button': 'Add activity',
      'fields': [
        {
          'name': 'activity.title',
          'kind': 'str',
          'required': true,
          'label': 'Activity title',
          'default': 'Example',
        },
        {
          'name': 'activity.author',
          'kind': 'str',
          'required': true,
          'label': 'Author',
          'default': 'Example',
        },
      ],
    },
  },
  {
    'kind': 'tool',
    'target': 'board.py:activities',
    'id': 'reader',
    'form': {
      'id': 'board.py:activities',
      'title': 'Recent activities',
      'fields': [],
    },
    'result': {
      'columns': ['title', 'author', 'created', 'code'],
      'fields': [
        {'name': 'title', 'kind': 'str'},
        {'name': 'author', 'kind': 'str'},
        {'name': 'created', 'kind': 'datetime'},
        {'name': 'code', 'kind': 'int'},
      ],
      'rows': [
        ['Actual input', 'Actual author', 'actual timestamp', 1],
      ],
      'presentation': {
        'shared': {
          'fields': ['title', 'author', 'created'],
        },
        'wide': <String, dynamic>{'kind': 'table'},
        'narrow': {'kind': 'cards', 'title': 'title', 'subtitle': 'author'},
      },
    },
  },
];

class _Host {
  final List<Data> blocks = _activities();
  final moves = <(String, int)>[];
  String? selected;
  String layout = 'grid';
  late StateSetter update;

  Future<void> show(WidgetTester t, {double width = 1080}) async {
    await t.binding.setSurfaceSize(Size(width, 760));
    addTearDown(() => t.binding.setSurfaceSize(null));
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: StatefulBuilder(
            builder: (_, redraw) {
              update = redraw;
              return VisualPreview(
                blocks: blocks,
                layout: layout,
                selected: selected,
                onMove: (id, gap) => moves.add((id, gap)),
                onSelect: (v) => redraw(() => selected = v),
              );
            },
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
  }
}

Finder _id(String id) => find.byKey(ValueKey(id));
Finder _select(int pane, String id) => _id('select:$pane:$id');

Future<void> _menu(WidgetTester t, String tooltip, String item) async {
  await t.tap(find.byTooltip(tooltip));
  await t.pumpAndSettle();
  final which = find.text(item).last;
  await t.ensureVisible(which);
  await t.tapAt(t.getCenter(which));
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'A shared design renders table and cards at simulated device widths',
    (t) async {
      final host = _Host();
      await host.show(t, width: 650);
      expect(find.text('Activity log'), findsNWidgets(2));
      expect(find.text('Add a note to this log.'), findsNWidgets(2));
      expect(find.byType(HugRecords), findsNWidgets(2));
      expect(find.byType(Table), findsOneWidget);
      expect(find.text('title'), findsOneWidget);
      expect(find.text('Morning walk'), findsNWidgets(2));
      expect(find.text('Robin Lee'), findsNWidgets(2));
      expect(find.text('created'), findsNWidgets(5));
      expect(find.text('code'), findsNothing);
      expect(find.text('Actual author'), findsNothing);
      expect(find.text('2026-03-01 09:30 UTC'), findsNWidgets(2));
      final left = t.getTopLeft(_select(0, 'writer'));
      final right = t.getTopLeft(_select(0, 'reader'));
      expect(left.dy, right.dy);
      expect(left.dx, lessThan(right.dx));
      expect(
        t.getTopLeft(_select(1, 'reader')).dy,
        greaterThan(t.getBottomLeft(_select(1, 'writer')).dy),
      );
      expect(
        t
            .widgetList<HugForm>(find.byType(HugForm))
            .every((w) => w.inert && w.chooseFile == null),
        isTrue,
      );
      expect(
        t
            .widgetList<FilledButton>(find.byType(FilledButton))
            .every((w) => !w.enabled),
        isTrue,
      );
      await t.tap(find.text('Add activity').first);
      await t.pumpAndSettle();
      expect(host.selected, 'writer');
      expect(host.moves, isEmpty);
    },
  );

  testWidgets(
    'Clicking a field selects it in both panes without running the form',
    (t) async {
      final host = _Host();
      await host.show(t);
      await t.tap(_select(0, 'writer/activity.author'));
      await t.pumpAndSettle();
      expect(host.selected, 'writer/activity.author');
      for (final i in [0, 1]) {
        final node = t.getSemantics(_select(i, host.selected!));
        expect(
          node.getSemanticsData().flagsCollection.isSelected,
          Tristate.isTrue,
        );
      }
      await t.tap(find.text('Recent activities').last);
      await t.pumpAndSettle();
      expect(host.selected, 'reader');
      expect(host.moves, isEmpty);
    },
  );

  testWidgets('Drop gaps and keyboard moves use the original list', (t) async {
    final host = _Host();
    await host.show(t);
    final drag = await t.startGesture(t.getCenter(_id('drag:1:title')));
    await drag.moveBy(const Offset(0, 28));
    await t.pump();
    await drag.moveTo(t.getCenter(_id('gap:0:3')));
    await t.pump();
    await drag.up();
    await t.pumpAndSettle();
    expect(host.moves, [('title', 3)]);
    for (var i = 0; i < 18; i++) {
      await t.sendKeyEvent(LogicalKeyboardKey.tab);
      await t.pump();
      if (FocusManager.instance.primaryFocus?.context
                  ?.findAncestorWidgetOfExactType<VisualPreview>() !=
              null &&
          find
              .ancestor(
                of: find.byWidget(
                  FocusManager.instance.primaryFocus!.context!.widget,
                ),
                matching: _select(0, 'intro'),
              )
              .evaluate()
              .isNotEmpty)
        break;
    }
    await t.sendKeyEvent(LogicalKeyboardKey.enter);
    await t.pumpAndSettle();
    expect(host.selected, 'intro');
    await t.sendKeyDownEvent(LogicalKeyboardKey.altLeft);
    await t.sendKeyEvent(LogicalKeyboardKey.arrowUp);
    await t.sendKeyEvent(LogicalKeyboardKey.arrowDown);
    await t.sendKeyUpEvent(LogicalKeyboardKey.altLeft);
    expect(host.moves, [('title', 3), ('intro', 0), ('intro', 3)]);
  });

  testWidgets(
    'Each pane can independently change size, state, text and appearance',
    (t) async {
      final host = _Host();
      await host.show(t, width: 680);
      await _menu(t, 'Preview 1 sample state', 'Empty');
      expect(find.text('No entries yet.'), findsOneWidget);
      await _menu(t, 'Preview 2 size', 'Android · 360 × 800');
      await _menu(t, 'Preview 2 display options', 'Enlarged text');
      await _menu(t, 'Preview 2 display options', 'Dark appearance');
      await _menu(t, 'Preview 2 sample state', 'Long text');
      expect(find.textContaining('A long example'), findsWidgets);
      final phone = t.element(_select(1, 'reader'));
      expect(MediaQuery.sizeOf(phone).width, 360);
      expect(MediaQuery.textScalerOf(phone).scale(10), 16);
      expect(Theme.of(phone).brightness, Brightness.dark);
      expect(
        Theme.of(t.element(_select(0, 'reader'))).brightness,
        Brightness.light,
      );
      await t.tap(find.byTooltip('Expand Preview 2'));
      await t.pumpAndSettle();
      expect(find.byType(HugRecords), findsOneWidget);
      await t.tap(find.byTooltip('Preview 2 at actual size'));
      await t.pumpAndSettle();
      await t.tap(find.byTooltip('Fit Preview 2 to width'));
      await t.pumpAndSettle();
      await t.tap(find.text('Compare sizes'));
      await t.pumpAndSettle();
      expect(find.text('No entries yet.'), findsOneWidget);
      expect(find.byType(HugRecords), findsNWidgets(2));
      await t.binding.setSurfaceSize(const Size(340, 640));
      await t.pumpAndSettle();
      expect(find.byType(HugRecords), findsOneWidget);
      await t.tap(find.byTooltip('Show preview 2'));
      await t.pumpAndSettle();
      expect(find.textContaining('A long example'), findsWidgets);
      expect(host.moves, isEmpty);
      expect(host.selected, isNull);
    },
  );

  testWidgets('Invalid mappings never reveal hidden or private columns', (
    t,
  ) async {
    final host = _Host();
    final result = host.blocks.last['result'];
    result['presentation']['wide']['fields'] = ['removed'];
    await host.show(t);
    expect(
      find.text('Check the result view and its fields in studio.'),
      findsOneWidget,
    );
    expect(find.text('code'), findsNothing);
    expect(find.byType(Table), findsNothing);
    host.update(() {
      result['columns'] = ['record._password'];
    });
    await t.pumpAndSettle();
    expect(find.textContaining('Check the result fields'), findsNWidgets(2));
    expect(find.textContaining('_password'), findsNothing);
    expect(find.byType(HugRecords), findsNothing);
    expect(host.moves, isEmpty);
  });

  testWidgets('A sidebar keeps introductory text with its tool in both panes', (
    t,
  ) async {
    final host = _Host()..layout = 'sidebar';
    host.blocks.add({'kind': 'text', 'id': 'notes', 'text': 'For reference'});
    await host.show(t);
    expect(find.text('Activity log'), findsNWidgets(2));
    expect(find.byType(HugRecords), findsNothing);
    await t.tap(find.text('Recent activities').first);
    await t.pumpAndSettle();
    expect(find.byType(HugRecords), findsNWidgets(2));
    expect(find.text('For reference'), findsNWidgets(2));
    expect(find.text('Activity log'), findsNothing);
    expect(host.selected, 'reader');
  });
}
