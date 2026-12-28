import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'page_image_test.dart' show project, tap;
import 'page_section_test.dart' show doc;

Future<List<String>> open(
  WidgetTester t, {
  bool numeric = false,
  bool draft = false,
  bool form = false,
}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = const Size(1510, 1030);
  addTearDown(t.view.reset);
  final saved = doc('section', true);
  final root = saved['page']['root'];
  final calls = <String>[];
  if (numeric) {
    saved['page_parameter'] = 'book_id';
    saved['page']['route'] = '/books/{book_id}';
    saved['readonly'] = 'Run the template';
  }
  if (draft) {
    saved.remove('readonly');
    saved.remove('shared');
    saved.remove('sections');
    root['children'] = [
      {
        'kind': 'heading',
        'properties': {
          'text': {'value': 'Edit me'},
        },
      },
    ];
  } else {
    root['children'] = [
      {
        'kind': 'row',
        'children': [
          {
            'kind': 'heading',
            'properties': {
              'text': {'value': 'First'},
            },
          },
          {
            'kind': 'heading',
            'properties': {
              'text': {'value': 'Second'},
            },
          },
        ],
      },
      root['children'][1],
      {'kind': 'opaque'},
      {
        'kind': 'form',
        'target': 'submit',
        'fields': <String>[if (form) 'task.note'],
        if (form)
          'preview_inputs': [
            {'name': 'task.note', 'control': 'text'},
          ],
        'properties': {
          'button': {'value': 'Submit example'},
        },
      },
    ];
  }
  Future<Data> request(Data message) async {
    calls.add(message['op']);
    return switch (message['op']) {
      'actors' => project,
      'open' => saved,
      _ => throw StateError('Unexpected request'),
    };
  }

  await t.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            onPressed: () => editPages(context, request, project, target: 3),
            child: const Text('Open'),
          ),
        ),
      ),
    ),
  );
  await tap(t, 'Open');
  if (draft) await tap(t, 'Heading level');
  if (!numeric) await tap(t, 'Compare page sizes');
  return calls;
}

Future<void> pick(WidgetTester t, Finder item) async {
  await t.ensureVisible(item);
  await t.pumpAndSettle();
  await t.tapAt(t.getCenter(item));
  await t.pumpAndSettle();
}

void main() {
  testWidgets('numeric page allows whole launch only even for literal forms', (
    t,
  ) async {
    await open(t, form: true, numeric: true);
    expect(find.text('Run app'), findsOneWidget);
    expect(find.textContaining('Run from component'), findsNothing);
    expect(find.textContaining('field task.note'), findsNothing);
  });
  testWidgets(
    'A field, its action and result select distinct addresses without invocation',
    (t) async {
      final calls = await open(t, form: true);
      await pick(t, find.text('Submit example').last);
      expect(
        find.text('Selected · action · form submit · 0.3'),
        findsOneWidget,
      );
      await pick(t, find.text('Result · No submission in preview').first);
      expect(
        find.text('Selected · result · form submit · 0.3'),
        findsOneWidget,
      );
      await pick(t, find.text('Task · Note').last);
      expect(
        find.text('Selected · field task.note · form submit · 0.3'),
        findsOneWidget,
      );
      await tap(t, 'Show in page');
      expect(
        find.text('Run from component 0.3 · field task.note'),
        findsOneWidget,
      );
      expect(calls, ['actors', 'open']);
    },
  );

  testWidgets(
    'Selections synchronize across page panes and jump to the exact saved placement',
    (t) async {
      final calls = await open(t);
      expect(find.text('Select layer'), findsOneWidget);
      expect(
        t
            .widget<TextButton>(find.widgetWithText(TextButton, 'Show in page'))
            .onPressed,
        isNull,
      );
      await pick(t, find.text('First').first);
      expect(find.text('Selected · heading · 0.0.0'), findsOneWidget);
      await pick(t, find.text('Second').last);
      expect(find.text('Selected · heading · 0.0.1'), findsOneWidget);
      final outlines = find.byWidgetPredicate(
        (w) =>
            w is DecoratedBox &&
            w.position == DecorationPosition.foreground &&
            w.decoration is BoxDecoration &&
            (w.decoration as BoxDecoration).border?.top.width == 3,
      );
      expect(
        find.ancestor(of: find.text('Second'), matching: outlines),
        findsNWidgets(2),
      );
      expect(
        find.ancestor(of: find.text('First'), matching: outlines),
        findsNothing,
      );
      await tap(t, 'Show in page');
      expect(
        Focus.of(t.element(find.text('heading · 0.0.1'))).hasPrimaryFocus,
        isTrue,
      );
      expect(calls, ['actors', 'open']);
    },
  );
  testWidgets(
    'Shared section selects its placed heading and form click cannot submit',
    (t) async {
      final calls = await open(t);
      await pick(t, find.text('Submit example').last);
      expect(find.text('Selected · form submit · 0.3'), findsOneWidget);
      await pick(t, find.text('Tools').first);
      expect(find.text('Selected · intro › heading · 0.1.1'), findsOneWidget);
      await tap(t, 'Select layer');
      expect(find.text('section intro · 0.1'), findsOneWidget);
      expect(find.text('intro › text · 0.1.0'), findsOneWidget);
      expect(find.textContaining('opaque'), findsNothing);
      await t.sendKeyEvent(LogicalKeyboardKey.escape);
      await t.pumpAndSettle();
      await tap(t, 'Show in page');
      expect(
        Focus.of(t.element(find.text('heading · 0.1.1'))).hasPrimaryFocus,
        isTrue,
      );
      expect(calls, ['actors', 'open']);
    },
  );
  testWidgets(
    'Keyboard layer chooser provides an alternative to selecting inside a preview',
    (t) async {
      final calls = await open(t);
      await tap(t, 'Select layer');
      await t.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      await t.pumpAndSettle();
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.textContaining('Selected · '), findsOneWidget);
      expect(calls, ['actors', 'open']);
    },
  );
  testWidgets('Unsaved heading draft stays inert', (t) async {
    final calls = await open(t, draft: true);
    expect(find.text('Select layer'), findsNothing);
    expect(find.text('Show in page'), findsNothing);
    await pick(t, find.text('Edit me').last);
    await t.tap(find.byTooltip('Close page preview'));
    await t.pumpAndSettle();
    expect(find.text('Level'), findsOneWidget);
    expect(calls, ['actors', 'open']);
  });
}
