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
  final nested = <(String, String?, int)>[];
  final moves = <(String, int)>[];
  String? selected;
  String layout = 'grid';
  late StateSetter update;

  Future<void> show(
    WidgetTester t, {
    double width = 1080,
    bool compare = true,
  }) async {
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
                onMoveInto: (id, parent, gap) => nested.add((id, parent, gap)),
                onMove: (id, gap) => moves.add((id, gap)),
                onSelect: (v) => redraw(() => selected = v),
              );
            },
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
    if (!compare) return;
    await t.tap(find.text('Compare'));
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
    'Single canvas fits and switches sizes without changing the design',
    (t) async {
      final host = _Host();
      await host.show(t, compare: false);
      double width(int pane) =>
          MediaQuery.sizeOf(t.element(_select(pane, 'writer'))).width;
      expect(find.byType(HugForm), findsOneWidget);
      expect(find.byTooltip('Preview 1 platform'), findsNothing);
      expect(width(0), 1064);
      for (final (name, size) in [
        ('Phone', 390),
        ('Tablet', 820),
        ('Desktop', 1064),
      ]) {
        await t.tap(find.text(name));
        await t.pumpAndSettle();
        expect(width(0), size);
      }
      await t.tap(find.byTooltip('Preview settings'));
      await t.pumpAndSettle();
      await _menu(t, 'Preview 1 platform', 'Windows');
      await t.tap(find.byType(Slider));
      await t.pumpAndSettle();
      expect(width(0), 1120);
      await t.tap(find.text('Fit'));
      await t.pumpAndSettle();
      expect(width(0), 1064);
      await t.tap(_select(0, 'writer/activity.author'));
      await t.pumpAndSettle();
      await t.tap(find.text('Phone'));
      await t.pumpAndSettle();
      await t.tap(find.text('Compare'));
      await t.pumpAndSettle();
      expect(width(0), 390);
      expect(width(1), 840);
      await t.tap(find.text('Single canvas'));
      await t.pumpAndSettle();
      expect(find.byType(HugForm), findsOneWidget);
      expect(host.selected, 'writer/activity.author');
      expect(host.moves, isEmpty);
      expect(host.nested, isEmpty);
    },
  );

  testWidgets(
    'Measure the active pane at logical width and select the overflow owner',
    (t) async {
      final host = _Host();
      host.blocks
        ..clear()
        ..addAll([
          {
            'kind': 'column',
            'label': 'Shelf',
            'id': 'shelf',
            'children': <Data>[
              {
                'kind': 'text',
                'id': 'capped',
                'text': 'Narrow caption',
                'max_width': 180,
              },
              {
                'kind': 'text',
                'id': 'long',
                'text': 'Fictional history ' * 80,
                'min_width': 550,
                'max_height': 64,
              },
              {
                'kind': 'heading',
                'id': 'onlyWide',
                'text': 'Desktop only',
                'variants': {
                  'narrow': {'visible': false},
                },
              },
            ],
          },
        ]);
      await host.show(t);
      await _menu(t, 'Preview 2 display options', 'Reading order & overflow');
      expect(find.text('1 layer scrolls internally.'), findsOneWidget);
      expect(find.text('1. Shelf'), findsOneWidget);
      expect(find.text('2. Narrow caption'), findsOneWidget);
      expect(find.textContaining('text · capped · 180 ×'), findsOneWidget);
      expect(find.textContaining('Horizontal overflow 192 px'), findsOneWidget);
      expect(find.textContaining('Vertical overflow'), findsOneWidget);
      expect(find.textContaining('4. Desktop only'), findsNothing);
      await t.tap(find.text('2. Narrow caption'));
      await t.pumpAndSettle();
      expect(host.selected, 'capped');
      expect(
        t
            .state<VisualPreviewState>(find.byType(VisualPreview))
            .selectedSize!
            .width,
        180,
      );
      await _menu(t, 'Preview 1 display options', 'Reading order & overflow');
      expect(find.textContaining('Horizontal overflow'), findsNothing);
      expect(find.textContaining('4. Desktop only'), findsOneWidget);
      await t.tap(find.text('Close'));
      await t.pumpAndSettle();
      expect(host.moves, isEmpty);
      expect(host.nested, isEmpty);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'Single form caps match bare and visually wrapped runtime roots',
    (t) async {
      final host = _Host();
      final writer = host.blocks[2];
      host.blocks
        ..clear()
        ..add(writer);
      await host.show(t);
      double width(int pane) => t.getSize(_select(pane, 'writer')).width;
      expect(width(0), 600);
      expect(width(1), 358);
      host.update(() => writer['padding'] = 8);
      await t.pumpAndSettle();
      expect(width(0), 808);
      expect(width(1), 358);
      host.update(() => writer.remove('padding'));
      await t.pumpAndSettle();
      expect(width(0), 600);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets('Both panes explain when the app reads a result', (t) async {
    final host = _Host();
    final result = host.blocks.last['result'] as Data;
    result['copy_columns'] = <String>[];
    result['passive_after'] = ['board.py:create'];
    await host.show(t);
    const passive = 'Sample result · App reads list when shown';
    const manual = 'Sample result · No refresh link detected';
    const declared = 'Sample result · App calls reader when shown';
    expect(find.text(passive), findsNWidgets(2));
    host.update(() => result['after'] = ['board.py:create']);
    await t.pumpAndSettle();
    expect(find.text(passive), findsNothing);
    expect(find.text(declared), findsNWidgets(2));
    host.update(() => host.blocks.removeWhere((b) => b['id'] == 'writer'));
    await t.pumpAndSettle();
    expect(find.text(declared), findsNothing);
    expect(find.text(manual), findsNWidgets(2));
    host.update(() => result['page_size'] = 2);
    await t.pumpAndSettle();
    expect(find.text(manual), findsNothing);
    expect(
      find.text('Restore a linked writer to preview this history.'),
      findsNWidgets(2),
    );
    expect(find.text('Actual input'), findsNothing);
  });

  testWidgets('Linked result filters stay inert and need a visible writer', (
    t,
  ) async {
    final host = _Host();
    final reader = host.blocks.last;
    reader['form'] = {
      ...reader['form'] as Data,
      'button': 'Find activities',
      'fields': [
        {
          'name': 'station',
          'label': 'Station',
          'required': false,
          'kind': 'choice',
          'choices': ['Bench', 'All'],
          'default': 'Bench',
        },
      ],
    };
    reader['result'] = {
      ...reader['result'] as Data,
      'after': ['board.py:create'],
      'filters': [
        {
          'name': 'station',
          'label': 'Station',
          'choices': ['Bench', 'All'],
          'selected': 1,
          'default': 'untrusted value',
        },
      ],
    };
    await host.show(t);
    expect(find.text('Find activities'), findsNothing);
    expect(find.text('Apply filters'), findsNWidgets(2));
    expect(find.text('Station · Recent activities'), findsNWidgets(2));
    expect(find.text('untrusted value'), findsNothing);
    final menus = t.widgetList<DropdownButtonFormField<String>>(
      find.byType(DropdownButtonFormField<String>),
    );
    expect(menus, hasLength(2));
    final disabled = find.bySemanticsLabel('Station · Recent activities All');
    expect(disabled, findsNWidgets(2));
    expect(
      t
          .getSemantics(disabled.first)
          .getSemanticsData()
          .flagsCollection
          .isEnabled,
      Tristate.isFalse,
    );
    for (final menu in menus) {
      expect(menu.initialValue, 'All');
      expect(menu.onChanged, isNull);
    }
    final buttons = find.widgetWithText(OutlinedButton, 'Apply filters');
    expect(buttons, findsNWidgets(2));
    expect(
      t.widgetList<OutlinedButton>(buttons).every((b) => !b.enabled),
      isTrue,
    );
    await t.tap(find.text('Apply filters').first);
    await t.pumpAndSettle();
    expect(host.selected, 'reader');
    expect(find.byType(HugRecords), findsNWidgets(2));

    host.update(() => reader['result']['page_size'] = 2);
    await t.pumpAndSettle();
    expect(find.text('Up to 2 per page · simulated'), findsNWidgets(2));
    expect(
      t
          .widgetList<HugRecords>(find.byType(HugRecords))
          .every((view) => view.rows.length == 2),
      isTrue,
    );
    expect(find.text('Older'), findsNWidgets(2));
    host.update(() => reader['result'].remove('page_size'));

    // A stale choice index cannot become a different selection or disclose
    // an unrelated fallback value.
    host.update(() => reader['result']['filters'][0]['selected'] = 2);
    await t.pumpAndSettle();
    expect(
      find.text('Check the filter choices before previewing.'),
      findsNWidgets(2),
    );
    expect(find.text('untrusted value'), findsNothing);
    expect(find.byType(DropdownButtonFormField<String>), findsNothing);

    // Removing the linked writer changes the live reader to a manual action.
    host.update(() {
      reader['result']['filters'][0]['selected'] = 1;
      host.blocks.removeWhere((b) => b['id'] == 'writer');
    });
    await t.pumpAndSettle();
    expect(find.text('Apply filters'), findsNothing);
    expect(find.text('Find activities'), findsNWidgets(2));
    expect(
      t.widgetList<HugForm>(find.byType(HugForm)).every((form) => form.inert),
      isTrue,
    );
  });

  testWidgets(
    'A shared design renders table and cards at simulated device widths',
    (t) async {
      final host = _Host();
      await host.show(t, width: 650);
      expect(find.text('Activity log'), findsNWidgets(2));
      expect(find.text('Add a note to this log.'), findsNWidgets(2));
      expect(find.byType(HugRecords), findsNWidgets(2));
      expect(find.byType(Table), findsOneWidget);
      expect(find.text('Title'), findsOneWidget);
      expect(find.text('Morning walk'), findsNWidgets(2));
      expect(find.text('Robin Lee'), findsNWidgets(2));
      expect(find.text('Created'), findsNWidgets(5));
      expect(find.text('Code'), findsNothing);
      expect(find.text('Actual author'), findsNothing);
      expect(find.text('2026-03-01 09:30:00+00:00'), findsNWidgets(2));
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
      await t.tap(find.bySemanticsLabel('Expand Preview 2'));
      await t.pumpAndSettle();
      expect(find.byType(HugRecords), findsOneWidget);
      await t.tap(find.bySemanticsLabel('Preview 2 at actual size'));
      await t.pumpAndSettle();
      await t.tap(find.bySemanticsLabel('Fit Preview 2 to width'));
      await t.pumpAndSettle();
      await t.tap(find.text('Compare'));
      await t.pumpAndSettle();
      expect(find.text('No entries yet.'), findsOneWidget);
      expect(find.byType(HugRecords), findsNWidgets(2));
      await t.binding.setSurfaceSize(const Size(340, 640));
      await t.pumpAndSettle();
      expect(find.byType(HugRecords), findsOneWidget);
      await t.tap(find.bySemanticsLabel('Show preview 2'));
      await t.pumpAndSettle();
      expect(find.textContaining('A long example'), findsWidgets);
      expect(host.moves, isEmpty);
      expect(host.selected, isNull);
    },
  );

  testWidgets('One simulated page search follows the width override', (
    t,
  ) async {
    final host = _Host();
    final result = host.blocks.last['result'];
    result['presentation'] = {
      'shared': <String, dynamic>{
        ...result['presentation']['shared'],
        'search': true,
      },
      'wide': {'kind': 'table'},
      'narrow': {'kind': 'cards', 'search': false},
    };
    await host.show(t);
    final search = find.descendant(
      of: find.byType(HugRecords),
      matching: find.byType(TextField),
    );
    expect(search, findsOneWidget);
    expect(t.widget<TextField>(search).enabled, isFalse);
  });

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
    expect(find.text('Code'), findsNothing);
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

  testWidgets(
    'Each sidebar searches locally and selects the same layer without editing',
    (t) async {
      final host = _Host()..layout = 'sidebar';
      host.blocks.last['form']['group'] = 'Archive';
      await host.show(t);
      final boxes = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == 'Search tools',
      );
      expect(boxes, findsNWidgets(2));
      await t.enterText(boxes.first, 'Archive');
      await t.pumpAndSettle();
      expect(find.text('create'), findsOneWidget);
      expect(find.text('Archive / activities'), findsNWidgets(2));
      expect(host.selected, isNull);
      await t.tap(find.text('Recent activities').first);
      await t.pumpAndSettle();
      expect(host.selected, 'reader');
      expect(find.byType(HugRecords), findsNWidgets(2));
      await t.enterText(boxes.last, 'Actual author');
      await t.pumpAndSettle();
      expect(find.text('No matching tools'), findsOneWidget);
      await t.binding.setSurfaceSize(const Size(390, 780));
      await t.pumpAndSettle();
      expect(find.text('No matching tools'), findsOneWidget);
      await t.tap(find.bySemanticsLabel('Show preview 1'));
      await t.pumpAndSettle();
      expect(t.widget<TextField>(boxes).controller!.text, 'Archive');
      await t.binding.setSurfaceSize(const Size(1430, 940));
      await t.pumpAndSettle();
      expect(t.widget<TextField>(boxes.last).controller!.text, 'Actual author');
      expect(host.selected, 'reader');
      expect(host.moves, isEmpty);
    },
  );

  testWidgets(
    'Only an automatic table indexes column captions in the tool chooser',
    (t) async {
      final host = _Host()..layout = 'sidebar';
      final result = host.blocks.last['result'];
      result['columns'] = ['receipt_code'];
      result['presentation'] = <String, dynamic>{};
      await host.show(t);
      final box = find
          .byWidgetPredicate(
            (w) => w is TextField && w.decoration?.labelText == 'Search tools',
          )
          .first;
      await t.enterText(box, 'receipt code');
      await t.pumpAndSettle();
      expect(find.text('No matching tools'), findsOneWidget);
      host.update(() => result['passive_after'] = ['board.py:create']);
      await t.pumpAndSettle();
      expect(find.text('No matching tools'), findsNothing);
      expect(find.text('activities'), findsNWidgets(2));
      expect(host.selected, isNull);
      expect(host.moves, isEmpty);
    },
  );

  testWidgets('Search includes fields on a second nested form', (t) async {
    final host = _Host()..layout = 'sidebar';
    final writer = host.blocks.removeAt(2);
    host.blocks.insert(2, {
      'id': 'desk',
      'kind': 'column',
      'label': 'Guest desk',
      'children': [
        <String, dynamic>{
          'kind': 'tool',
          'id': 'visitor',
          'target': 'board.py:visit',
          'form': {'title': 'Visitor', 'fields': []},
        },
        writer,
      ],
    });
    await host.show(t);
    final box = find
        .byWidgetPredicate(
          (w) => w is TextField && w.decoration?.labelText == 'Search tools',
        )
        .first;
    await t.enterText(box, 'Activity title');
    await t.pumpAndSettle();
    expect(find.text('Guest desk'), findsNWidgets(2));
    expect(find.text('activities'), findsOneWidget);
    expect(host.selected, isNull);
    expect(host.moves, isEmpty);
  });

  testWidgets('Zoom names follow the pane and current scale', (t) async {
    final host = _Host();
    await host.show(t);
    Finder named(String label) =>
        find.byWidgetPredicate((w) => w is Icon && w.semanticLabel == label);
    await t.tap(named('Expand Preview 1'));
    await t.pumpAndSettle();
    await t.tap(named('Preview 1 at actual size'));
    await t.pumpAndSettle();
    await t.tap(named('Fit Preview 1 to width'));
    await t.pumpAndSettle();
    await t.tap(find.text('Compare'));
    await t.pumpAndSettle();
    expect(named('Expand Preview 2'), findsOneWidget);
    expect(host.moves, isEmpty);
    expect(host.selected, isNull);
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

  testWidgets(
    'Error and denial simulations never dispatch or retain a stale result',
    (t) async {
      final host = _Host();
      await host.show(t);
      for (final state in {
        'Loading': 'Loading…',
        'Invalid': 'Check the inputs',
        'Denied': 'You do not have access',
        'Offline': 'Reconnect',
        'Failed': 'The request failed',
        'Saved, refresh failed': 'Retry the read without submitting again',
      }.entries) {
        await _menu(t, 'Preview 1 sample state', state.key);
        expect(find.textContaining(state.value), findsWidgets);
        expect(find.byType(HugRecords), findsOneWidget);
        expect(find.text('Morning walk'), findsOneWidget);
      }
      await _menu(t, 'Preview 1 sample state', 'Single');
      expect(
        t.widget<HugRecords>(find.byType(HugRecords).first).rows,
        hasLength(1),
      );
      expect(host.selected, isNull);
      expect(host.moves, isEmpty);
    },
  );

  testWidgets(
    'A visible result does not jump when selected and an offscreen one is revealed',
    (t) async {
      final host = _Host();
      await host.show(t);
      final title = _select(1, 'title');
      final top = t.getTopLeft(title).dy;
      host.update(() => host.selected = 'reader');
      await t.pumpAndSettle();
      expect(t.getTopLeft(title).dy, closeTo(top, 0.1));
      final last = {'id': 'tail', 'kind': 'heading', 'text': 'End'};
      host.update(() {
        host.blocks.add(last);
        host.selected = 'tail';
      });
      await t.pumpAndSettle();
      expect(_select(1, 'tail').hitTestable(), findsOneWidget);
      host.update(() => host.selected = 'title');
      await t.pumpAndSettle();
      expect(title.hitTestable(), findsOneWidget);
    },
  );

  testWidgets('No-op drops and unknown field projections stay inert', (
    t,
  ) async {
    final host = _Host();
    host.blocks[2]['form']['fields'][0]['name'] = 'nested._private';
    host.blocks.insert(1, {'id': 'space', 'kind': 'spacer'});
    await host.show(t);
    expect(find.byType(HugForm), findsNothing);
    expect(
      find.textContaining('Check the input annotations'),
      findsNWidgets(2),
    );
    expect(find.textContaining('_private'), findsNothing);
    final drag = await t.startGesture(t.getCenter(_id('drag:0:title')));
    await drag.moveBy(const Offset(0, 24));
    await t.pump();
    await drag.moveTo(t.getCenter(_id('gap:1:1')));
    await t.pump();
    await drag.up();
    await t.pumpAndSettle();
    expect(host.moves, isEmpty);
  });

  testWidgets(
    'Result view changes keep the same public rows and reject invalid timeline mappings',
    (t) async {
      final host = _Host();
      final wide = host.blocks.last['result']['presentation']['wide'];
      wide.addAll({'kind': 'timeline', 'time': 'created', 'title': 'title'});
      await host.show(t);
      expect(find.text('2026-03-01'), findsOneWidget);
      expect(find.text('2026-03-01 09:30:00+00:00'), findsOneWidget);
      for (final kind in ['grid', 'list']) {
        host.update(() {
          wide.remove('time');
          wide['kind'] = kind;
        });
        await t.pumpAndSettle();
        expect(find.text('Morning walk'), findsNWidgets(2));
        expect(find.text('Robin Lee'), findsNWidgets(2));
        expect(find.text('Code'), findsNothing);
      }
      host.update(() => wide.addAll({'kind': 'timeline', 'time': 'title'}));
      await t.pumpAndSettle();
      expect(
        find.text('Check the result view and its fields in studio.'),
        findsOneWidget,
      );
      expect(find.text('Morning walk'), findsOneWidget);
    },
  );

  testWidgets(
    'Nested tabs follow the selected tool and its input in both panes',
    (t) async {
      final host = _Host();
      final forms = host.blocks.sublist(2);
      host.blocks.removeRange(2, 4);
      host.blocks.add({
        'kind': 'tabs',
        'id': 'tabs',
        'children': [
          {...forms[0], 'label': 'Write'},
          {...forms[1], 'label': 'Read'},
        ],
      });
      await host.show(t);
      expect(find.byType(HugForm), findsNWidgets(2));
      expect(find.byType(HugRecords), findsNothing);
      await t.tap(find.text('Read').first);
      await t.pumpAndSettle();
      expect(host.selected, 'reader');
      expect(find.byType(HugRecords), findsNWidgets(2));
      host.update(() => host.selected = 'writer/activity.author');
      await t.pumpAndSettle();
      expect(find.byType(HugForm), findsNWidgets(2));
      expect(find.byType(HugRecords), findsNothing);
      // Flutter retains the previous tab offstage for state preservation.
      // Its reader must not enter the active pane's reading order.
      await _menu(t, 'Preview 1 display options', 'Reading order & overflow');
      expect(find.textContaining('tool · writer ·'), findsOneWidget);
      expect(find.textContaining('tool · reader ·'), findsNothing);
      expect(find.text('4. New activity'), findsOneWidget);
      await t.tap(find.text('Close'));
      await t.pumpAndSettle();
      expect(host.selected, 'writer/activity.author');
    },
  );

  testWidgets(
    'Nested drops carry the parent and reject a container into itself',
    (t) async {
      final host = _Host();
      host.blocks[1] = {
        'id': 'panel',
        'kind': 'card',
        'label': 'Details',
        'children': [
          host.blocks[1],
          {'id': 'info', 'kind': 'help', 'text': 'Add a note.'},
        ],
      };
      await host.show(t);
      Future<void> drag(String id) async {
        final move = await t.startGesture(t.getCenter(_id('drag:0:$id')));
        await move.moveBy(const Offset(0, 30));
        await t.pump();
        await move.moveTo(t.getCenter(_id('gap:1:panel:1')));
        await t.pump();
        await move.up();
        await t.pumpAndSettle();
      }

      await drag('title');
      expect(host.nested, [('title', 'panel', 1)]);
      await drag('panel');
      expect(host.nested, [('title', 'panel', 1)]);
      expect(host.moves, isEmpty);
    },
  );

  testWidgets('Dragging into a decorative stack keeps tools outside it', (
    t,
  ) async {
    final host = _Host();
    host.blocks[1] = {
      'id': 'decoration',
      'kind': 'stack',
      'children': <Data>[],
    };
    await host.show(t);
    Future<void> drag(String id) async {
      final drag = await t.startGesture(t.getCenter(_id('drag:0:$id')));
      await drag.moveBy(const Offset(0, 24));
      await t.pump();
      await drag.moveTo(t.getCenter(_id('gap:1:decoration:0')));
      await t.pump();
      await drag.up();
      await t.pumpAndSettle();
    }

    await drag('writer');
    expect(host.nested, isEmpty);
    await drag('title');
    expect(host.nested, [('title', 'decoration', 0)]);
  });
}
