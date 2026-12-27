import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const _writer = {
  'id': 'draft',
  'kind': 'form',
  'title': 'New task',
  'button': 'Add task',
  'fields': [
    {'name': 'task.title', 'label': 'Title', 'kind': 'str'},
    {'name': 'task.notes', 'label': 'Notes', 'kind': 'str', 'rows': 2},
    {'name': 'reminder', 'label': 'Reminder', 'kind': 'str'},
  ],
};
const _selection = {
  'kind': 'selection',
  'title': 'title',
  'fields': ['notes', 'title'],
};
const _mapping = {'task.title': 'title', 'task.notes': 'notes'};
const _reader = {
  'id': 'history',
  'kind': 'table',
  'title': 'Tasks',
  'automatic': true,
  'columns': ['Heading', 'Hidden', 'Description'],
  'field_names': ['title', 'hidden', 'notes'],
  'presentation': {'shared': _selection},
  'prefill': {'target': 'draft', 'fields': _mapping},
};
const _rows = [
  ['Pack', 'hidden-one', 'Light'],
  ['Pack', 'hidden-two', 'Large\nbag'],
];

Future<void> _tap(WidgetTester t, Finder finder) async {
  await t.ensureVisible(finder);
  await t.pumpAndSettle();
  await t.tap(finder);
  await t.pumpAndSettle();
}

Future<void> _select(WidgetTester t) async {
  await _tap(t, find.byType(DropdownButton<int>));
  await _tap(t, find.text('2 · Pack').last);
}

TextField _input(WidgetTester t, int index) =>
    t.widget<TextField>(find.byType(TextField).at(index));

List<String> _values(WidgetTester t) => t
    .widgetList<TextField>(find.byType(TextField))
    .map((f) => f.controller!.text)
    .toList();

Future<void> _open(
  WidgetTester t,
  List<Data> calls, {
  Data reader = _reader,
  Data writer = _writer,
  List<List<String>> Function()? read,
}) async {
  await t.pumpWidget(
    Application(
      key: UniqueKey(),
      request: (message) async {
        calls.add(message);
        return switch (message['action']) {
          'open' => {
            'root': {
              'kind': 'column',
              'children': [
                {'kind': 'tool', 'visual_block': true, 'control': writer},
                reader,
              ],
            },
          },
          'read' => {'rows': read?.call() ?? _rows},
          'submit' => {'result': 'Saved'},
          _ => throw StateError('Unexpected call'),
        };
      },
    ),
  );
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'Local search follows the selected duplicate while it stays on this page',
    (t) async {
      final calls = <Data>[];
      await _open(
        t,
        calls,
        reader: {
          ..._reader,
          'presentation': {
            'shared': {..._selection, 'search': true},
          },
        },
      );
      await _select(t);
      final search = find.byType(TextField).last;
      final picker = find.byType(DropdownButton<int>);
      for (final (query, position) in [('LARGE', 0), ('', 1), ('bag', 0)]) {
        await t.enterText(search, query);
        await t.pumpAndSettle();
        expect(t.widget<DropdownButton<int>>(picker).value, position);
        expect(find.text('Large\nbag'), findsOneWidget);
      }
      await _tap(t, find.text('Prefill form'));
      expect(find.textContaining(r'Large\nbag'), findsOneWidget);
      await _tap(t, find.text('Cancel'));
      await t.enterText(search, 'Light');
      await t.pumpAndSettle();
      expect(find.text('Prefill form'), findsNothing);
      await _tap(t, find.bySemanticsLabel('Clear search'));
      expect(t.widget<DropdownButton<int>>(picker).value, isNull);
      expect(find.text('Prefill form'), findsNothing);
      expect(_values(t), ['', '', '', '']);
      expect(calls.map((c) => c['action']), ['open', 'read']);
    },
  );

  testWidgets(
    'An identical fresh page without search dismisses a pending copy',
    (t) async {
      final calls = <Data>[];
      await _open(
        t,
        calls,
        reader: {..._reader, 'every': 30},
        read: () => [..._rows],
      );
      await _select(t);
      await _tap(t, find.text('Prefill form'));
      expect(find.text('Replace fields'), findsOneWidget);
      await t.pump(const Duration(seconds: 30));
      await t.pumpAndSettle();
      expect(find.text('Replace fields'), findsNothing);
      expect(find.text('Prefill form'), findsNothing);
      expect(calls.map((c) => c['action']), ['open', 'read', 'read']);
      expect(_values(t), ['', '', '']);
      await t.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Search uses the filtered row and drops review on fresh snapshot',
    (t) async {
      final calls = <Data>[];
      await _open(
        t,
        calls,
        reader: {
          ..._reader,
          'every': 30,
          'presentation': {
            'shared': {..._selection, 'search': true},
          },
        },
        read: () => [..._rows],
      );
      await t.enterText(find.byType(TextField).last, 'large');
      await t.testTextInput.receiveAction(TextInputAction.search);
      await t.pumpAndSettle();
      await _tap(t, find.byType(DropdownButton<int>));
      await _tap(t, find.text('1 · Pack').last);
      await _tap(t, find.text('Prefill form'));
      expect(find.textContaining(r'Large\nbag'), findsOneWidget);
      expect(calls.map((m) => m['action']), ['open', 'read']);
      await t.pump(const Duration(seconds: 30));
      await t.pumpAndSettle();
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.text('Prefill form'), findsNothing);
      expect(_values(t), ['', '', '', 'large']);
      await t.pumpWidget(const SizedBox());
    },
  );
  testWidgets(
    'Review a visible row and copy only mapped text without a request',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(360, 840);
      addTearDown(t.view.reset);
      final calls = <Data>[];
      await _open(t, calls);
      const draft = ['Original', 'Private draft', 'Keep this'];
      for (final (i, value) in draft.indexed) {
        await t.enterText(find.byType(TextField).at(i), value);
      }
      expect(find.text('Prefill form'), findsNothing);
      await _select(t);
      expect(_values(t), draft);
      await _tap(t, find.text('Prefill form'));
      expect(find.textContaining('task.notes'), findsOneWidget);
      expect(find.textContaining(r'Large\nbag'), findsOneWidget);
      expect(find.textContaining('hidden-'), findsNothing);
      expect(find.bySemanticsLabel(RegExp('hidden-')), findsNothing);
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.byType(AlertDialog), findsNothing);
      expect(_values(t), draft);

      await _tap(t, find.text('Prefill form'));
      await _tap(t, find.text('Replace fields'));
      expect(_values(t), ['Pack', 'Large\nbag', 'Keep this']);
      expect(_input(t, 0).focusNode!.hasFocus, isTrue);
      expect(calls.map((m) => m['action']), ['open', 'read']);
      await _tap(t, find.text('Add task'));
      expect(calls.last, {
        'action': 'submit',
        'id': 'draft',
        'values': {
          'task.title': 'Pack',
          'task.notes': 'Large\nbag',
          'reminder': 'Keep this',
        },
      });
      expect(calls, hasLength(3));
    },
  );

  testWidgets(
    'Changing the draft or refreshing a page invalidates replacement',
    (t) async {
      final calls = <Data>[];
      var rows = _rows;
      await _open(
        t,
        calls,
        reader: {..._reader, 'every': 30},
        read: () => rows,
      );
      await _select(t);
      await _tap(t, find.text('Prefill form'));
      _input(t, 1).controller!.text = 'Changed';
      await _tap(t, find.text('Replace fields'));
      expect(find.textContaining('The draft changed'), findsOneWidget);
      expect(_values(t), ['', 'Changed', '']);

      await _tap(t, find.text('Prefill form'));
      rows = _rows.reversed.toList();
      await t.pump(const Duration(seconds: 30));
      await t.pumpAndSettle();
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.text('Prefill form'), findsNothing);
      expect(_values(t), ['', 'Changed', '']);
      expect(calls.map((m) => m['action']), ['open', 'read', 'read']);
      await t.pumpWidget(const SizedBox());
    },
  );

  testWidgets('A new field mapping cannot reuse a pending confirmation', (
    t,
  ) async {
    final key = GlobalKey<State<HugForm>>();
    Widget host(Map<String, String> fields) => MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: Column(
            children: [
              HugForm(
                key: key,
                form: _writer,
                submit: (_) => throw StateError('Unexpected submit'),
              ),
              HugRecords(
                fieldNames: const ['title', 'hidden', 'notes'],
                columns: const ['Heading', 'Hidden', 'Description'],
                presentation: const {'shared': _selection},
                rows: _rows,
                prefill: (form: key, fields: fields),
              ),
            ],
          ),
        ),
      ),
    );
    await t.pumpWidget(host(_mapping));
    await _select(t);
    await _tap(t, find.text('Prefill form'));
    expect(find.text('Replace fields'), findsOneWidget);
    await t.pumpWidget(host({'task.title': 'title', 'task.notes': 'title'}));
    await t.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
    expect(find.text('Prefill form'), findsNothing);
    expect(_values(t), ['', '', '']);
    await _select(t);
    await _tap(t, find.text('Prefill form'));
    await _tap(t, find.text('Replace fields'));
    expect(_values(t), ['Pack', 'Pack', '']);
  });

  testWidgets(
    'Reject hidden, identity, private and breakpoint-dependent sources',
    (t) async {
      final calls = <Data>[];
      for (final reader in [
        for (final source in [
          'hidden',
          'missing',
          'owner_id',
          '_private',
          'token',
        ])
          {
            ..._reader,
            'field_names': [
              'title',
              source == 'missing' ? 'hidden' : source,
              'notes',
            ],
            if (source != 'hidden' && source != 'missing')
              'presentation': {
                'shared': {
                  ..._selection,
                  'fields': ['title', source],
                },
              },
            'prefill': {
              'target': 'draft',
              'fields': {'task.title': source},
            },
          },
        for (final extra in [
          {'narrow': _selection},
          {'wide': _selection},
          {
            'targets': {'dark': _selection},
          },
        ])
          {
            ..._reader,
            'presentation': {'shared': _selection, ...extra},
          },
      ]) {
        await _open(t, calls, reader: reader);
        await _select(t);
        expect(find.text('Prefill form'), findsNothing);
      }
      expect(calls.where((m) => m['action'] == 'submit'), isEmpty);
    },
  );

  testWidgets('Any incompatible destination prevents every replacement', (
    t,
  ) async {
    final calls = <Data>[];
    for (final bad in [
      {'name': 'other'},
      {'kind': 'int'},
      {'reference': true},
      {'nullable': true},
      {
        'kind': 'choice',
        'choices': ['Only'],
      },
      {'kind': 'file'},
    ]) {
      await _open(
        t,
        calls,
        writer: {
          ..._writer,
          'fields': [
            {'name': 'task.title', 'kind': 'str', 'default': 'Original'},
            {'name': 'task.notes', 'kind': 'str', ...bad},
          ],
        },
      );
      await _select(t);
      await _tap(t, find.text('Prefill form'));
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.textContaining('Cannot copy'), findsOneWidget);
      expect(_input(t, 0).controller!.text, 'Original');
    }
    expect(calls.where((m) => m['action'] == 'submit'), isEmpty);
  });
}
