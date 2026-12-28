import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/unique_preview.dart';
import 'package:material_ui/material_ui.dart';

Future<void> show(
  WidgetTester t, {
  bool exact = true,
  bool nullable = false,
  bool unknown = false,
}) async {
  await t.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: UniquePreview(
          record: 'Activity',
          field: 'title',
          rule: {
            if (!unknown) 'case_sensitive': exact,
            'line': 8,
            if (!exact) 'alias': 'Label',
          },
          nullable: nullable,
        ),
      ),
    ),
  );
}

Future<void> tap(WidgetTester t, String text) async {
  final item = find.text(text);
  await t.ensureVisible(item);
  await t.pumpAndSettle();
  await t.tap(item);
  await t.pumpAndSettle();
}

void main() {
  testWidgets('Exact comparison and keyboard open and close', (t) async {
    await show(t);
    expect(find.text('hug.Unique · Exact code points'), findsOneWidget);
    expect(find.text('Python line 8'), findsOneWidget);
    await t.sendKeyEvent(LogicalKeyboardKey.tab);
    await t.pumpAndSettle();
    await t.sendKeyEvent(LogicalKeyboardKey.enter);
    await t.pumpAndSettle();
    expect(find.text('Uniqueness · Activity.title'), findsOneWidget);
    expect(find.textContaining('No records inspected'), findsOneWidget);
    expect(find.textContaining('Conflict ·'), findsOneWidget);
    expect(find.text('None'), findsNothing);
    await tap(t, 'reading');
    expect(find.text('Compare “Reading” and “reading”'), findsOneWidget);
    expect(find.textContaining('Distinct keys'), findsOneWidget);
    await tap(t, 'Empty text');
    expect(find.text('Compare two empty strings'), findsOneWidget);
    expect(find.textContaining('Empty text counts'), findsOneWidget);
    await t.sendKeyEvent(LogicalKeyboardKey.escape);
    await t.pumpAndSettle();
    expect(find.text('Close preview'), findsNothing);
  });

  testWidgets('Folded labels, scope and nullable behavior use fixed samples', (
    t,
  ) async {
    await show(t, exact: false, nullable: true);
    expect(find.text('hug.Unique · Ignore case'), findsOneWidget);
    expect(find.text('Python line 8 · via Label'), findsOneWidget);
    await tap(t, 'Preview uniqueness');
    expect(find.textContaining('NFC → casefold → NFC'), findsOneWidget);
    await tap(t, 'reading');
    await tap(t, 'Same household');
    expect(find.textContaining('Conflict ·'), findsOneWidget);
    await tap(t, 'Different households');
    expect(find.textContaining('Separate households'), findsOneWidget);
    await tap(t, 'Local collection');
    await tap(t, 'None');
    expect(find.textContaining('Skipped ·'), findsOneWidget);
    expect(find.textContaining('Archiving keeps'), findsOneWidget);
    expect(find.textContaining('pending change'), findsOneWidget);
    expect(find.textContaining('migration separately'), findsOneWidget);
    await tap(t, 'Close preview');
    expect(find.text('Close preview'), findsNothing);
  });

  testWidgets('Migration impact is separate and uses only the displayed pair', (
    t,
  ) async {
    await show(t);
    await tap(t, 'Preview uniqueness');
    await tap(t, 'Review migration impact');
    expect(find.textContaining('Blocked by a duplicate'), findsOneWidget);
    expect(
      find.text('collection.plan_migration(unique="title")'),
      findsOneWidget,
    );
    await tap(t, 'Back to examples');
    await tap(t, 'reading');
    await tap(t, 'Review migration impact');
    expect(find.textContaining('No duplicate in this pair'), findsOneWidget);
    await tap(t, 'Back to examples');
    await tap(t, 'Same household');
    await tap(t, 'Review migration impact');
    expect(
      find.textContaining('synchronized schema is unsupported'),
      findsOneWidget,
    );
    expect(find.textContaining('plan_migration'), findsNothing);
  });

  testWidgets('Missing case mode is not inferred', (t) async {
    await show(t, unknown: true);
    expect(find.text('Preview uniqueness'), findsNothing);
    expect(find.textContaining('Inspect the uniqueness rule'), findsOneWidget);
  });
}
