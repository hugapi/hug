import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_record.dart';
import 'package:material_ui/material_ui.dart';

Finder _field(String label) => find.byWidgetPredicate(
  (w) => w is TextField && w.decoration?.labelText == label,
);

String _value(WidgetTester t, String label) =>
    t.widget<TextField>(_field(label)).controller!.text;

Future<void> _tap(WidgetTester t, Finder finder) async {
  await t.ensureVisible(finder);
  await t.pumpAndSettle();
  await t.tap(finder);
  await t.pumpAndSettle();
}

Future<void> _enter(WidgetTester t, String label, String value) async {
  await t.ensureVisible(_field(label));
  await t.enterText(_field(label), value);
  await t.pumpAndSettle();
}

Future<List<Data?>> _start(
  WidgetTester t, {
  Data? initial,
  double width = 880,
  double scale = 1,
}) async {
  final replies = <Data?>[];
  await t.binding.setSurfaceSize(Size(width, 780));
  addTearDown(() => t.binding.setSurfaceSize(null));
  await t.pumpWidget(
    MaterialApp(
      builder: (_, child) => MediaQuery(
        data: MediaQueryData(
          size: Size(width, 780),
          textScaler: TextScaler.linear(scale),
        ),
        child: child!,
      ),
      home: Scaffold(
        body: Builder(
          builder: (context) => TextButton(
            onPressed: () async =>
                replies.add(await recordPlan(context, initial: initial)),
            child: const Text('Start'),
          ),
        ),
      ),
    ),
  );
  await _tap(t, find.text('Start'));
  expect(
    t.widget<TextField>(_field('Record name')).focusNode!.hasFocus,
    isTrue,
  );
  return replies;
}

const _existing = <String, dynamic>{
  'record': 'Inspection',
  'path': 'dispatch.py',
  'writer': 'add_inspection',
  'reader': 'recent',
  'parameter': 'entry',
  'fields': [
    {'name': 'score', 'kind': 'float'},
    {'name': 'passed', 'kind': 'bool'},
  ],
  'timestamp': null,
};

void main() {
  testWidgets('Uniqueness follows text fields and needs a deliberate reset', (
    t,
  ) async {
    final plans = await _start(t, width: 380);
    await _enter(t, 'Record name', 'Activity');
    expect(find.text('Unique field 1'), findsNothing);
    await _tap(t, find.text('Keep records in SQLite'));
    await _tap(t, find.text('Unique field 1'));
    await _tap(t, find.text('Ignore case for field 1'));
    await _tap(t, find.text('Open canvas'));
    expect(plans.single!['fields'].single['unique'], 'folded');
    final changed = await _start(t, initial: plans.single);
    expect(find.textContaining('reading conflict'), findsOneWidget);
    await _tap(t, find.text('Keep records in SQLite'));
    await _tap(t, find.text('Update canvas'));
    expect(changed, isEmpty);
    await _tap(t, find.text('Unique field 1'));
    await _tap(t, find.text('Update canvas'));
    expect(changed.single!['fields'].single.containsKey('unique'), isFalse);
  });

  testWidgets('Local storage is explicit and reversible before saving', (
    t,
  ) async {
    final plans = await _start(t, width: 380);
    await _enter(t, 'Record name', 'Activity');
    await _tap(t, find.text('Keep records in SQLite'));
    expect(find.textContaining('activities.sqlite3'), findsOneWidget);
    await _tap(t, find.text('Open canvas'));
    expect(plans.single!['storage'], 'sqlite');
    final changed = await _start(t, initial: plans.single);
    expect(find.textContaining('activities.sqlite3'), findsOneWidget);
    await _tap(t, find.text('Keep records in SQLite'));
    await _tap(t, find.text('Update canvas'));
    expect(changed.single!.containsKey('storage'), isFalse);
  });

  testWidgets(
    'Singular class and editable collection suggest linked Python names',
    (t) async {
      final plans = await _start(t);
      await _enter(t, 'Record name', 'Activity');
      expect(_value(t, 'Collection name'), 'activities');
      await _tap(t, find.text('Add field'));
      expect(
        t.widget<TextField>(_field('Field 2 name')).focusNode!.hasFocus,
        isTrue,
      );
      await _enter(t, 'Field 2 name', 'author');
      await _tap(t, find.text('Open canvas'));
      expect(plans, [
        {
          'path': 'activities.py',
          'record': 'Activity',
          'reader': 'activities',
          'writer': 'create_activity',
          'parameter': 'activity',
          'timestamp': 'timestamp',
          'fields': [
            {'name': 'title', 'kind': 'str'},
            {'name': 'author', 'kind': 'str'},
          ],
        },
      ]);
    },
  );

  testWidgets(
    'Manual names survive record and collection renames and timestamp toggles',
    (t) async {
      final plans = await _start(t, width: 380);
      await _enter(t, 'Record name', 'SafetyCheck');
      await _tap(t, find.text('Python names'));
      expect(_value(t, 'Parameter name'), 'safety_check');
      expect(_value(t, 'Create function'), 'create_safety_check');
      expect(_value(t, 'New Python file'), 'safety_checks.py');
      await _enter(t, 'Collection name', 'open_checks');
      expect(_value(t, 'New Python file'), 'open_checks.py');
      await _enter(t, 'New Python file', 'records.py');
      await _enter(t, 'Create function', 'save_check');
      await _enter(t, 'Record name', 'DailyEntry');
      await _enter(t, 'Collection name', 'open_entries');
      expect(_value(t, 'New Python file'), 'records.py');
      expect(_value(t, 'Parameter name'), 'daily_entry');
      expect(_value(t, 'Create function'), 'save_check');
      await _enter(t, 'Timestamp field', 'recorded_at');
      await _tap(t, find.text('Generated timestamp'));
      expect(_field('Timestamp field'), findsNothing);
      await _tap(t, find.text('Generated timestamp'));
      expect(_value(t, 'Timestamp field'), 'recorded_at');
      await _tap(t, find.text('Open canvas'));
      expect(plans.single, {
        'path': 'records.py',
        'record': 'DailyEntry',
        'reader': 'open_entries',
        'writer': 'save_check',
        'parameter': 'daily_entry',
        'timestamp': 'recorded_at',
        'fields': [
          {'name': 'title', 'kind': 'str'},
        ],
      });
    },
  );

  testWidgets(
    'Move a typed field via keyboard and undo a removal by cancelling the edit',
    (t) async {
      final plans = await _start(
        t,
        initial: _existing,
        width: 360,
        scale: 1.45,
      );
      expect(_field('Timestamp field'), findsNothing);
      await _enter(t, 'Field 2 name', 'approved');
      await t.sendKeyDownEvent(LogicalKeyboardKey.altLeft);
      await t.sendKeyEvent(LogicalKeyboardKey.arrowUp);
      await t.sendKeyUpEvent(LogicalKeyboardKey.altLeft);
      await t.pumpAndSettle();
      expect(_value(t, 'Field 1 name'), 'approved');
      await _tap(t, find.byTooltip('Remove field 2'));
      expect(_field('Field 2 name'), findsNothing);
      await _tap(t, find.text('Cancel'));
      expect(plans, [null]);
      await _tap(t, find.text('Start'));
      expect(_value(t, 'Field 1 name'), 'score');
      expect(_value(t, 'Field 2 name'), 'passed');
      await _tap(t, find.text('Update canvas'));
      expect(plans, [null, _existing]);
    },
  );

  testWidgets('Types and stable identities follow drag, add and reorder', (
    t,
  ) async {
    final plans = await _start(t, initial: _existing);
    final handle = find.byIcon(Icons.drag_indicator).first;
    await t.ensureVisible(handle);
    await t.pumpAndSettle();
    final pointer = await t.startGesture(t.getCenter(handle));
    await t.pumpAndSettle();
    for (var i = 0; i < 6; i++) {
      await pointer.moveBy(const Offset(0, 14));
      await t.pump(const Duration(milliseconds: 35));
    }
    await t.pumpAndSettle();
    await pointer.up();
    await t.pumpAndSettle();
    expect(_value(t, 'Field 1 name'), 'passed');
    await _tap(t, find.text('Add field'));
    await _enter(t, 'Field 3 name', 'visits');
    await _tap(t, find.text('Field 3 type'));
    await _tap(t, find.text('Integer · int').last);
    await _tap(t, find.byTooltip('Move field 3 up'));
    await _tap(t, find.text('Update canvas'));
    expect(plans, [
      {
        ..._existing,
        'fields': [
          {'name': 'passed', 'kind': 'bool'},
          {'name': 'visits', 'kind': 'int'},
          {'name': 'score', 'kind': 'float'},
        ],
      },
    ]);
  });

  testWidgets(
    'Reject private, duplicate, reserved and path names without losing input',
    (t) async {
      final plans = await _start(t);
      Future<void> deny(String reason) async {
        await _tap(t, find.text('Open canvas'));
        expect(plans, isEmpty);
        expect(find.textContaining(reason), findsOneWidget);
      }

      await _enter(t, 'Record name', '_Private');
      await deny('public Python name');
      await _enter(t, 'Record name', 'Box');
      await _enter(t, 'Collection name', 'class');
      await deny('public Python name');
      await _enter(t, 'Collection name', 'create_box');
      await deny('different names');
      await _enter(t, 'Collection name', 'boxes');
      await _enter(t, 'Timestamp field', 'title');
      await deny('different name');
      await _tap(t, find.text('Generated timestamp'));
      await _enter(t, 'New Python file', '../other.py');
      await _tap(t, find.text('Python names'));
      await deny('module name');
      expect(_value(t, 'New Python file'), '../other.py');
      await _enter(t, 'New Python file', 'boxes.py');
      await _tap(t, find.text('Open canvas'));
      expect(plans.single?['timestamp'], isNull);
      expect(plans.single?['reader'], 'boxes');
    },
  );
}
