import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'form_updates_test.dart' show Data, page;

void main() {
  final inputs = find.byType(TextField);
  final save = find.byType(FilledButton);
  const fields = [
    {'name': 'task.title', 'kind': 'str', 'label': 'Title'},
    {'name': 'task.code', 'kind': 'str', 'label': 'Code'},
  ];
  Future<Data> never(Data values) => throw StateError('No submit expected');

  testWidgets('A contextual field launch focuses the exact leaf just once', (
    t,
  ) async {
    Widget build() => page(
      fields,
      never,
      options: {'initial_field': 'task.code'},
      autofocusFirst: true,
    );
    await t.pumpWidget(build());
    await t.pumpAndSettle();
    expect(t.widget<TextField>(inputs.last).focusNode!.hasFocus, isTrue);
    await t.enterText(inputs.first, 'draft');
    await t.pumpWidget(build());
    await t.pumpAndSettle();
    expect(t.widget<TextField>(inputs.first).focusNode!.hasFocus, isTrue);
    expect(find.text('draft'), findsOneWidget);
  });

  testWidgets('Action launch focuses without dispatch', (t) async {
    var calls = 0;
    await t.pumpWidget(
      page(fields, (values) async {
        calls++;
        return {'result': 'Saved'};
      }, options: {'initial_action': true}),
    );
    await t.pumpAndSettle();
    expect(t.widget<FilledButton>(save).focusNode!.hasFocus, isTrue);
    expect(calls, 0);
  });

  testWidgets(
    'Result launch offers a focused idle heading, then a real result',
    (t) async {
      var calls = 0;
      await t.pumpWidget(
        page(fields, (values) async {
          calls++;
          return {'result': 'Saved'};
        }, options: {'initial_result': true, 'result_label': 'Receipt'}),
      );
      await t.pumpAndSettle();
      expect(Focus.of(t.element(find.text('Receipt'))).hasFocus, isTrue);
      expect(find.text('Submit to see a result.'), findsOneWidget);
      expect(calls, 0);
      await t.tap(save);
      await t.pumpAndSettle();
      expect(find.text('Submit to see a result.'), findsNothing);
      expect(find.text('Receipt'), findsOneWidget);
      expect(find.text('Saved'), findsOneWidget);
      expect(calls, 1);
    },
  );

  testWidgets('Inert previews never change focus or claim results', (t) async {
    for (final options in [
      {'initial_result': true},
      {'initial_action': true},
      {'initial_field': 'task.code'},
    ]) {
      await t.pumpWidget(page(fields, never, inert: true, options: options));
      await t.pumpAndSettle();
      expect(t.widget<FilledButton>(save).focusNode!.hasFocus, isFalse);
      expect(t.widget<TextField>(inputs.last).focusNode!.hasFocus, isFalse);
      expect(find.text('Submit to see a result.'), findsNothing);
    }
  });

  testWidgets(
    'Equal list factory descriptions keep drafts; changed defaults reset',
    (t) async {
      Widget build(List<String> values) => page([
        {
          'name': 'tags',
          'label': 'Tags',
          'kind': 'strings',
          'default': values,
          'max_items': 4,
        },
      ], never);
      await t.pumpWidget(build([]));
      await t.tap(find.text('Add item to Tags'));
      await t.pumpAndSettle();
      await t.enterText(inputs, 'draft');
      await t.pumpWidget(build([]));
      await t.pumpAndSettle();
      expect(find.text('draft'), findsOneWidget);
      await t.pumpWidget(build(['new']));
      await t.pumpAndSettle();
      expect(find.text('draft'), findsNothing);
      expect(find.text('new'), findsOneWidget);
    },
  );
}
