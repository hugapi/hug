import 'dart:async';
import 'dart:io';

import 'package:flutter/gestures.dart' show PointerDeviceKind;
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:APP_NAME/collection_store.dart';
import 'package:APP_NAME/main.dart';
import 'package:APP_NAME/feed.dart';

class _LocalTransport extends HttpOverrides {}

void main() {
  test('a pending local feed does not create an edit conflict', () async {
    if (!Platform.isLinux) return;
    // The test runner has no sibling service. The first read remains pending
    // until Process.start fails asynchronously.
    final client = HttpClient();
    try {
      final read = expectLater(
        fetchReading(Uri.parse('hug-local:/api/sample'), client),
        throwsA(isA<ProcessException>()),
      );
      final reply = await postEntry(Uri.parse('hug-local:/api/record'), {
        'cents': 33,
      });
      expect(reply.message, contains('Entry not sent'));
      expect(reply.code, 503);
      await read;
    } finally {
      client.close(force: true);
    }
  });

  test(
    'calendar and clock fields validate local values without normalization',
    () {
      for (final entry in {
        'date': (
          ['0001-01-01', '2000-02-29', '9999-12-31'],
          ['0000-01-01', '1900-02-29', '2100-02-29', '2026-04-31', '2028-2-29'],
        ),
        'time': (
          ['00:00', '23:59:59', '23:59:59.999', '08:30:01.5'],
          ['24:00', '12:60', '10:01:60', '09:00Z', '10:01.4', '00:00:00.1111'],
        ),
        'datetime': (
          ['2024-03-10T02:30', '2028-02-29T09:30:00.007'],
          [
            '2028-02-29 09:30',
            '2024-03-10T02:30-08:00',
            '2028-02-29T12:00Z',
            '2027-02-29T08:30',
          ],
        ),
      }.entries) {
        final field = <String, dynamic>{'type': entry.key, 'required': true};
        for (final value in entry.value.$1) {
          expect(fieldValue(field, value), value);
        }
        for (final value in ['', ...entry.value.$2]) {
          expect(
            () => fieldValue(field, value),
            throwsFormatException,
            reason: value,
          );
        }
        expect(fieldValue({...field, 'required': false}, ''), isNull);
      }
    },
  );

  testWidgets(
    'local picker cancellation keeps the date, focus and milliseconds',
    (tester) async {
      final submissions = <Node>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: PreviewForm(
                {
                  'button': 'Schedule',
                  'fields': [
                    {
                      'name': 'start',
                      'label': 'Start',
                      'type': 'datetime',
                      'control': 'datetime-local',
                      'required': true,
                    },
                    {
                      'name': 'at',
                      'label': 'At',
                      'type': 'time',
                      'control': 'time',
                      'required': false,
                    },
                  ],
                },
                endpoint: Uri.parse('https://example.test/api/schedule'),
                submit: (_, values) async {
                  submissions.add(values);
                  return 'Confirmed';
                },
              ),
            ),
          ),
        ),
      );
      final start = find.byType(TextFormField).first;
      Future<void> tap(Finder f) async {
        await tester.tap(f);
        await tester.pumpAndSettle();
      }

      await tester.enterText(start, '2100-02-29T15:40');
      await tap(find.text('Schedule'));
      expect(submissions, isEmpty);
      expect(find.textContaining('Use a valid'), findsOneWidget);
      const value = '2028-02-29T15:40:03.125';
      await tester.enterText(start, value);
      await tap(find.byIcon(Icons.calendar_today).first);
      await tap(find.text('OK'));
      await tap(find.text('Cancel'));
      expect(find.text(value), findsOneWidget);
      await tap(find.byIcon(Icons.calendar_today).first);
      await tap(find.text('OK'));
      await tap(find.text('OK'));
      expect(
        tester
            .widget<EditableText>(find.byType(EditableText).first)
            .focusNode
            .hasFocus,
        isTrue,
      );
      expect(submissions, isEmpty);
      await tap(find.text('Schedule'));
      expect(submissions.single, {'start': value});
    },
  );
  testWidgets(
    'nullable false and zero survive denial and hidden invalid drafts',
    (tester) async {
      final submitted = <Node>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: PreviewForm(
                {
                  'fields': [
                    {
                      'label': 'Copies',
                      'name': 'count',
                      'type': 'int',
                      'control': 'number',
                      'required': false,
                      'nullable': true,
                      'numericHint': 4,
                      'bounds': {
                        'limits': {'ge': 0},
                        'requirement': 'at least 0',
                      },
                    },
                    {
                      'label': 'Proof',
                      'name': 'flag',
                      'type': 'bool',
                      'control': 'select',
                      'required': false,
                      'nullable': true,
                    },
                  ],
                  'button': 'Print',
                },
                endpoint: Uri.parse('https://example.test/api/print'),
                submit: (_, values) async {
                  submitted.add(values);
                  return 'Access denied.';
                },
              ),
            ),
          ),
        ),
      );
      Future<void> tap(Finder target) async {
        await tester.ensureVisible(target);
        await tester.tap(target);
        await tester.pumpAndSettle();
      }

      Future<void> pick(String key, String value) async {
        await tap(find.byKey(ValueKey(key)));
        await tap(find.text(value).last);
      }

      expect(find.text('Default: 4'), findsOneWidget);
      await pick('mode:count', 'Enter value');
      await tester.enterText(find.byType(TextFormField), '-1');
      await pick('mode:flag', 'Enter value');
      await pick('flag', 'No');
      await tap(find.text('Print'));
      expect(submitted, isEmpty);
      expect(find.textContaining('Outside limits.'), findsOneWidget);
      await pick('mode:count', 'Send None');
      await tap(find.text('Print'));
      expect(submitted.single, {'count': null, 'flag': false});
      expect(find.text('Access denied.'), findsOneWidget);
      await pick('mode:count', 'Enter value');
      expect(find.text('-1'), findsOneWidget);
      await tester.enterText(find.byType(TextFormField), '0');
      await tap(find.text('Print'));
      expect(submitted.last, {'count': 0, 'flag': false});
      expect(find.text('0'), findsOneWidget);
    },
  );
  testWidgets(
    'nullable fields distinguish empty, omitted, literal and null values',
    (tester) async {
      final submitted = <Node>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: PreviewForm(
                {
                  'fields': [
                    {
                      'name': 'note',
                      'label': 'Note',
                      'control': 'text',
                      'type': 'str',
                      'required': true,
                      'nullable': true,
                    },
                    {
                      'name': 'stock',
                      'label': 'Stock',
                      'control': 'select',
                      'type': 'choice',
                      'required': false,
                      'nullable': true,
                      'choices': ['none', 'default'],
                    },
                  ],
                  'button': 'Send',
                },
                endpoint: Uri.parse('https://example.test/api/nullable'),
                submit: (_, values) async {
                  submitted.add(values);
                  return 'Confirmed';
                },
              ),
            ),
          ),
        ),
      );
      Future<void> tap(Finder target) async {
        await tester.tap(target);
        await tester.pumpAndSettle();
      }

      Future<void> pick(String key, String value) async {
        await tap(find.byKey(ValueKey(key)));
        await tap(find.text(value).last);
      }

      await tap(find.text('Send'));
      expect(submitted, isEmpty);
      expect(find.text('Required'), findsOneWidget);
      await pick('mode:note', 'Enter value');
      await tap(find.text('Send'));
      expect(submitted.single, {'note': ''});
      await tester.enterText(find.byType(TextFormField), 'draft');
      await pick('mode:note', 'Send None');
      await pick('mode:stock', 'Enter value');
      await tap(find.text('Send'));
      expect(submitted, hasLength(1));
      expect(find.text('Required'), findsOneWidget);
      await pick('stock', 'none');
      await tap(find.text('Send'));
      expect(submitted.last, {'note': null, 'stock': 'none'});
      await pick('mode:note', 'Enter value');
      await pick('mode:stock', 'Send None');
      await tap(find.text('Send'));
      expect(submitted.last, {'note': 'draft', 'stock': null});
      await pick('mode:stock', 'Use Python default');
      await tap(find.text('Send'));
      expect(submitted.last, {'note': 'draft'});
    },
  );
  testWidgets(
    'Narrow screens show complete range and length diagnostics at larger text sizes',
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(320, 800);
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          home: MediaQuery(
            data: const MediaQueryData(textScaler: TextScaler.linear(1.3)),
            child: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: PreviewForm(
                  {
                    'fields': [
                      {
                        'type': 'str',
                        'name': 'label',
                        'label': 'Name',
                        'required': true,
                        'bounds': {
                          'limits': {'min': 2, 'max': 40},
                          'requirement':
                              'at least 2 and at most 40 characters long',
                        },
                      },
                      {
                        'type': 'int',
                        'control': 'currency',
                        'name': 'cents',
                        'label': 'Amount',
                        'required': true,
                        'bounds': {
                          'limits': {'ge': -100000000, 'le': 100000000},
                          'requirement':
                              'at least -100000000 and at most 100000000',
                        },
                      },
                    ],
                    'button': 'Save',
                  },
                  endpoint: Uri.parse('https://example.test/api/record'),
                  submit: (url, values) async => fail('Invalid submission'),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.enterText(find.byKey(const ValueKey('label')), 'a');
      await tester.enterText(find.byKey(const ValueKey('cents')), '1000000.01');
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      final errors = find.textContaining('Outside limits.');
      expect(errors, findsNWidgets(2));
      for (final error in tester.renderObjectList<RenderParagraph>(errors)) {
        expect(
          error.didExceedMaxLines,
          isFalse,
          reason: error.text.toPlainText(),
        );
      }
    },
  );

  test(
    'Portable rules validate code points and numeric boundaries before sending',
    () {
      Node field(String type, Node limits) => {
        'type': type,
        'bounds': {
          'scalar': type,
          'limits': limits,
          'requirement': 'within bounds',
        },
      };
      final text = field('str', {'min': 2, 'max': 2});
      expect(fieldValue(text, '🌿a'), '🌿a');
      expect(fieldValue(text, 'e\u0301'), 'e\u0301');
      expect(() => fieldValue(text, '🌿'), throwsFormatException);
      expect(() => fieldValue(text, 'abc'), throwsFormatException);
      final number = field('float', {'gt': 0.5, 'lt': 2});
      expect(fieldValue(number, ''), isNull);
      expect(fieldValue(number, '1.5'), 1.5);
      for (final value in ['0.5', '2']) {
        expect(() => fieldValue(number, value), throwsFormatException);
      }
      final cents = {
        ...field('int', {'ge': 100, 'le': 250}),
        'control': 'currency',
      };
      expect(guidance(cents), 'Enter 1.00 to 2.50.');
      expect(fieldValue(cents, '1'), 100);
      expect(fieldValue(cents, '2.50'), 250);
      expect(() => fieldValue(cents, '0.99'), throwsFormatException);
      expect(() => fieldValue(cents, '2.51'), throwsFormatException);
    },
  );

  testWidgets(
    'theme honors control geometry, interaction colors and reduced motion',
    (tester) async {
      final dir = Directory.systemTemp.createTempSync();
      addTearDown(() => dir.deleteSync(recursive: true));
      final doc = <String, dynamic>{
        'title': 'Proof',
        'tokens': <String, dynamic>{
          'font': 'Georgia, serif',
          'paper': '#f7f0e8',
          'darkPaper': '#111111',
          'ink': '#103744',
          'hover': '#fcffe0',
          'focus': '#099366',
          'radius': '16px',
          'border': '3px',
          'duration': '125ms',
          'shadow': '0px 4px 10px #504020',
          'gradient': 'linear-gradient(90deg, #fffeee, #fffddd)',
        },
        'root': {
          'kind': 'form',
          'fields': [
            {
              'label': 'Name',
              'name': 'memo',
              'type': 'str',
              'control': 'text',
              'required': true,
            },
          ],
          'button': 'Review',
          'action': null,
        },
      };
      Future<ThemeData> show(bool reduced) async {
        await tester.pumpWidget(
          MediaQuery(
            data: MediaQueryData(
              disableAnimations: reduced,
              platformBrightness: tester.platformDispatcher.platformBrightness,
            ),
            child: Surface(doc, dir),
          ),
        );
        await tester.pumpAndSettle();
        return Theme.of(tester.element(find.byType(FilledButton)));
      }

      final theme = await show(false);
      final style = theme.filledButtonTheme.style!;
      expect(style.animationDuration, const Duration(milliseconds: 125));
      expect(
        style.backgroundColor!.resolve({WidgetState.hovered}),
        color('#fcffe0'),
      );
      expect(
        style.side!.resolve({WidgetState.focused})!.color,
        color('#099366'),
      );
      expect(style.shadowColor!.resolve({}), color('#504020'));
      expect(style.elevation!.resolve({}), 5);
      expect(style.elevation!.resolve({WidgetState.disabled}), 0);
      expect(theme.textButtonTheme.style!.elevation, isNull);
      expect(theme.outlinedButtonTheme.style!.elevation, isNull);
      final border =
          theme.inputDecorationTheme.enabledBorder! as OutlineInputBorder;
      expect(border.borderRadius, BorderRadius.circular(16));
      expect(border.borderSide.width, 3);
      final backdrop = tester
          .widgetList<DecoratedBox>(find.byType(DecoratedBox))
          .map((e) => e.decoration)
          .whereType<BoxDecoration>()
          .where((e) => e.gradient != null)
          .single;
      final gradient = backdrop.gradient! as LinearGradient;
      expect((gradient.end as Alignment).x, closeTo(1, 0.001));
      expect(gradient.colors, [color('#fffeee'), color('#fffddd')]);
      tester.platformDispatcher.platformBrightnessTestValue = Brightness.dark;
      addTearDown(tester.platformDispatcher.clearPlatformBrightnessTestValue);
      await show(false);
      expect(
        Theme.of(tester.element(find.byType(FilledButton)))
            .scaffoldBackgroundColor,
        color('#111111'),
      );
      expect(
        tester
            .widgetList<DecoratedBox>(find.byType(DecoratedBox))
            .map((e) => e.decoration)
            .whereType<BoxDecoration>()
            .where((e) => e.gradient != null),
        isEmpty,
      );
      await tester.enterText(find.byType(TextField), 'Draft');
      expect(
        (await show(true)).filledButtonTheme.style!.animationDuration,
        Duration.zero,
      );
      expect(find.text('Draft'), findsOneWidget);
    },
  );

  test('custom font and adjacent image override token fallbacks', () {
    const style = SurfaceStyle({
      'fontFile': 'book.ttf',
      'font': 'Georgia, serif',
      'backgroundImage': 'paper.jpg',
      'gradient': 'linear-gradient(45deg, #123456, #ffffff)',
    });
    expect(style.fonts, ['Custom', 'Georgia', 'serif']);
    final image = style.backdrop(const Size(200, 500)).image!;
    expect((image.image as AssetImage).assetName, 'paper.jpg');
    expect(image.fit, BoxFit.cover);
    expect(
      const SurfaceStyle({'gradient': 'radial-gradient(red,blue)'})
          .backdrop(const Size(100, 100))
          .gradient,
      isNull,
    );
  });
  testWidgets('public choices preserve strings, required fields and omission', (
    tester,
  ) async {
    final field = <String, dynamic>{
      'type': 'choice',
      'control': 'select',
      'name': 'paper',
      'label': 'Paper',
      'required': true,
      'choices': ['true', 'Satin'],
    };
    expect(() => fieldValue(field, 'unknown'), throwsFormatException);
    final submitted = <Node>[];
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: PreviewForm(
            {
              'fields': [
                field,
                {
                  ...field,
                  'name': 'other',
                  'label': 'Other',
                  'required': false,
                },
              ],
              'button': 'Print',
            },
            endpoint: Uri.parse('https://example.test/api/print'),
            submit: (_, values) async {
              submitted.add(values);
              return 'Confirmed';
            },
          ),
        ),
      ),
    );
    await tester.tap(find.text('Print'));
    await tester.pumpAndSettle();
    expect(submitted, isEmpty);
    await tester.tap(find.text('Choose an option'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('true').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Print'));
    await tester.pumpAndSettle();
    expect(submitted, [
      {'paper': 'true'},
    ]);
  });
  for (final mode in ['before', 'after', 'retry', 'retryConflict']) {
    testWidgets('persistent journal protects confirmed entries ($mode)', (
      tester,
    ) async {
      final dir = Directory.systemTemp.createTempSync();
      addTearDown(() => dir.deleteSync(recursive: true));
      final file = File('${dir.path}/records.json')
        ..writeAsStringSync('broken');
      const other = '[{"label":"Other","cents":400}]';
      final lock = Directory('${file.path}.lock');
      var calls = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: Register(
                {
                  'persist': true,
                  'items': [],
                  'button': 'Record',
                  'fields': [
                    {
                      'type': 'str',
                      'name': 'label',
                      'label': 'Description',
                      'required': true,
                    },
                    {
                      'type': 'int',
                      'name': 'cents',
                      'label': 'Cents',
                      'required': true,
                    },
                  ],
                },
                Uri.parse('https://example.test/api/test'),
                file,
                tokens: {},
                post: (uri, values) async {
                  calls++;
                  if (mode == 'after') file.writeAsStringSync(other);
                  if (mode.startsWith('retry')) {
                    File(lock.path).deleteSync();
                    lock.createSync();
                  }
                  return (
                    code: 200,
                    message: null,
                    data: {'label': 'Accepted', 'cents': 200},
                  );
                },
              ),
            ),
          ),
        ),
      );
      expect(find.text('BALANCE'), findsNothing);
      expect(find.text('Record'), findsNothing);
      file.writeAsStringSync('[]');
      await tester.tap(find.text('Retry opening'));
      await tester.pumpAndSettle();
      final fields = find.byType(TextField);
      await tester.enterText(fields.at(1), 'Draft');
      await tester.enterText(fields.last, '210');
      if (mode == 'before') file.writeAsStringSync(other);
      Future<void> clickAndWait(String action, String expected) async {
        final target = find.text(action);
        await tester.ensureVisible(target);
        await tester.tap(target);
        for (
          var i = 0;
          i < 100 && find.textContaining(expected).evaluate().isEmpty;
          i++
        ) {
          await tester.runAsync(
            () => Future<void>.delayed(const Duration(milliseconds: 10)),
          );
          await tester.pump(const Duration(milliseconds: 25));
        }
        expect(find.textContaining(expected), findsOneWidget);
      }

      if (mode == 'before') {
        await clickAndWait('Record', 'Entry not sent');
        expect(calls, 0);
      } else {
        await clickAndWait('Record', 'Do not resubmit');
        expect(
          tester.widget<SelectableText>(find.byType(SelectableText)).data,
          contains('Accepted'),
        );
        expect(
          tester.widget<FilledButton>(find.byType(FilledButton)).enabled,
          isFalse,
        );
        if (mode.startsWith('retry')) {
          await tester.tap(find.text('Retry local save'));
          await tester.pump();
          for (
            var i = 0;
            i < 100 && find.text('Retry local save').evaluate().isEmpty;
            i++
          ) {
            await tester.runAsync(
              () => Future<void>.delayed(const Duration(milliseconds: 10)),
            );
            await tester.pump(const Duration(milliseconds: 25));
          }
          expect(find.textContaining('Do not resubmit'), findsOneWidget);
          lock.deleteSync();
        }
        if (mode == 'retryConflict') {
          file.writeAsStringSync(other);
          await clickAndWait('Retry local save', 'Journal changed');
          expect(find.textContaining('Do not resubmit'), findsOneWidget);
        }
        if (mode == 'retry') {
          await clickAndWait('Retry local save', 'Saved on this device.');
          expect(
            CollectionStore(file).open('register', []).single['label'],
            'Accepted',
          );
          expect(find.textContaining('Do not resubmit'), findsNothing);
          expect(find.text('Draft'), findsNothing);
        }
        expect(calls, 1);
      }
      if (mode != 'retry') {
        expect(file.readAsStringSync(), other);
        expect(find.text('Retry local save'), findsNothing);
      }
    });
  }
  test('register snapshots refuse unknown fields and keep exact cents', () {
    expect(decodeCollection('[]', 'register'), isEmpty);
    expect(
      () => decodeCollection(
        '[{"label":"Test","cents":1,"other":"private"}]',
        'register',
      ),
      throwsFormatException,
    );
    expect(
      () => decodeCollection('[{"label":"Test","cents":1.5}]', 'register'),
      throwsFormatException,
    );
    expect(
      formatAmount(BigInt.parse('-9007199254740991'), 'USD'),
      r'-$90,071,992,547,409.91',
    );
  });

  testWidgets(
    'register rolls back, uses confirmed values and filters locally',
    (tester) async {
      final dir = Directory.systemTemp.createTempSync();
      addTearDown(() => dir.deleteSync(recursive: true));
      final file = File('${dir.path}/journal.json');
      var calls = 0;
      final first = Completer<FormReply>();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: Register(
                {
                  'items': [
                    {'label': 'Seed', 'cents': 1000},
                  ],
                  'fields': [
                    {
                      'type': 'str',
                      'name': 'label',
                      'label': 'Description',
                      'required': true,
                    },
                    {
                      'type': 'int',
                      'control': 'currency',
                      'name': 'cents',
                      'label': 'Amount',
                      'bounds': {
                        'scalar': 'int',
                        'limits': {'ge': -200, 'le': 200},
                        'requirement': 'at least -200 and at most 200',
                      },
                      'required': true,
                    },
                  ],
                  'button': 'Record',
                },
                Uri.parse('https://example.test/api/record'),
                file,
                tokens: {},
                post: (uri, values) async {
                  expect(values, {'label': 'Draft', 'cents': -125});
                  calls++;
                  if (calls == 1) return first.future;
                  if (calls == 2) {
                    return (
                      code: 200,
                      message: null,
                      data: {'label': 'Confirmed', 'cents': -120},
                    );
                  }
                  return (
                    code: 200,
                    message: null,
                    data: {'label': 'Private', 'cents': 1, 'extra': 'hidden'},
                  );
                },
              ),
            ),
          ),
        ),
      );
      final inputs = find.byType(TextField);
      await tester.enterText(inputs.at(1), 'Draft');
      await tester.enterText(inputs.last, '-2.01');
      expect(calls, 0);
      Future<void> click(String label) async {
        final target = find.text(label);
        await tester.ensureVisible(target);
        await tester.tap(target);
        await tester.pumpAndSettle();
      }

      await click('Record');
      expect(find.textContaining('Outside limits.'), findsOneWidget);
      await tester.enterText(inputs.last, '-1.25');
      await tester.pumpAndSettle();
      expect(find.textContaining('Outside limits.'), findsNothing);
      expect(calls, 0);
      await click('Record');
      expect(find.text(r'$8.75'), findsOneWidget);
      first.complete((code: 400, message: 'Rejected', data: null));
      await tester.pumpAndSettle();
      expect(find.text('Rejected'), findsOneWidget);
      expect(find.text(r'$8.75'), findsNothing);
      await click('Record');
      expect(find.text(r'$8.80'), findsOneWidget);
      await tester.enterText(inputs.first, 'con');
      await tester.pumpAndSettle();
      expect(find.text('Seed'), findsNothing);
      expect(find.text('Confirmed'), findsOneWidget);
      await click('Undo');
      expect(find.text('No matching entries'), findsOneWidget);
      await click('Redo');
      expect(find.text('Confirmed'), findsOneWidget);
      expect(calls, 2);
      await click('Record');
      expect(calls, 2);
      expect(find.text('Required'), findsNWidgets(2));
      expect(find.text('Added for this session.'), findsNothing);
      await tester.enterText(inputs.at(1), 'Draft');
      await tester.enterText(inputs.last, '-1.25');
      await click('Record');
      expect(find.textContaining('Outcome unknown'), findsOneWidget);
      expect(find.text('Private'), findsNothing);
      expect(file.existsSync(), isFalse);
    },
  );
  test('local feed and form ask for plain JSON and bypass proxies', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => server.close(force: true));
    final endpoint = Uri.parse('http://127.0.0.1:${server.port}/api/sample');
    final requests = <String>[];
    server.listen((req) async {
      requests.add(
        '${req.method} ${req.headers.value(HttpHeaders.acceptEncodingHeader)}',
      );
      await req.drain<void>();
      req.response.headers.contentType = ContentType.json;
      req.response.write('{"value":2.5}');
      await req.response.close();
    });
    await HttpOverrides.runWithHttpOverrides(() async {
      final client = HttpClient()..findProxy = (_) => 'PROXY 127.0.0.1:1';
      try {
        expect((await fetchReading(endpoint, client)).value, 2.5);
        expect(await postForm(endpoint, {}), 'Result: {"value":2.5}');
      } finally {
        client.close(force: true);
      }
    }, _LocalTransport());
    expect(requests, ['GET identity', 'POST identity']);
  });

  testWidgets('feed palette changes with platform brightness', (tester) async {
    final display = tester.binding.platformDispatcher;
    addTearDown(display.clearPlatformBrightnessTestValue);
    Color? accent;
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) {
            accent = surfaceAccent(context, {
              'accent': '#101040',
              'darkAccent': '#ffee00',
            });
            return const SizedBox();
          },
        ),
      ),
    );
    display.platformBrightnessTestValue = Brightness.dark;
    await tester.pumpAndSettle();
    expect(accent, color('#ffee00'));
    display.platformBrightnessTestValue = Brightness.light;
    await tester.pumpAndSettle();
    expect(accent, color('#101040'));
  });
  testWidgets('empty board opens with an add action', (tester) async {
    final directory = Directory.systemTemp.createTempSync();
    addTearDown(() => directory.deleteSync(recursive: true));
    await tester.pumpWidget(
      Surface({
        'title': 'New project',
        'tokens': <String, dynamic>{},
        'root': {'kind': 'board', 'key': 'empty', 'items': []},
      }, directory),
    );
    expect(find.text('Add card'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('Add card'));
    await tester.pumpAndSettle();
    expect(find.byType(TextFormField), findsOneWidget);
  });

  testWidgets('keyboard movement and local undo return to the same position', (
    tester,
  ) async {
    final directory = Directory.systemTemp.createTempSync();
    addTearDown(() => directory.deleteSync(recursive: true));
    await tester.pumpWidget(
      Surface({
        'title': 'Planning',
        'tokens': <String, dynamic>{},
        'root': {
          'kind': 'board',
          'key': 'trip',
          'items': [
            {'title': 'Coast', 'detail': 'Walk', 'x': 2, 'y': 3},
          ],
        },
      }, directory),
    );
    final card = find.text('Coast');
    final start = tester.getTopLeft(card);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
    await tester.pump();
    expect(tester.getTopLeft(card).dx, greaterThan(start.dx));
    await tester.tap(find.text('Undo'));
    await tester.pump();
    expect(tester.getTopLeft(card), start);
    await tester.runAsync(() async {
      for (var i = 0; i < 100; i++) {
        if (find.text('Saved on this device').evaluate().isNotEmpty) break;
        await Future<void>.delayed(const Duration(milliseconds: 5));
      }
    });
    await tester.pump();
  });

  testWidgets('local arithmetic changes and resets without an action', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: Calculation({
            'title': 'Print run',
            'inputs': {
              'copies': {'label': 'Copies', 'min': 1, 'max': 9, 'initial': 3},
            },
            'outputs': {
              'Margin': [
                '*',
                'copies',
                ['-', 30, 12],
              ],
            },
          }),
        ),
      ),
    );
    expect(find.text('Margin · 54'), findsOneWidget);
    final slider = tester.getSemantics(find.byType(Slider)).getSemanticsData();
    expect(slider.label, 'Copies');
    expect(slider.value, '3');
    expect(slider.increasedValue, '4');
    await tester.tap(find.byType(Slider));
    await tester.pumpAndSettle();
    expect(find.text('Margin · 90'), findsOneWidget);
    await tester.tap(find.text('Reset inputs'));
    await tester.pumpAndSettle();
    expect(find.text('Margin · 54'), findsOneWidget);
  });

  testWidgets('projected inputs are editable without granting a submission', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: PreviewForm({
            'fields': [
              {
                'name': 'memo',
                'type': 'str',
                'control': 'textarea',
                'label': 'Notes',
                'hint': 'No personal data',
                'rows': 3,
                'required': true,
              },
              {
                'name': 'rush',
                'type': 'bool',
                'control': 'select',
                'label': 'Rush order',
                'required': true,
              },
              {
                'name': 'box',
                'type': 'bool',
                'control': 'select',
                'label': 'Package',
                'required': false,
              },
            ],
            'button': 'Send',
            'action': null,
          }),
        ),
      ),
    );
    final notes = find.byKey(const ValueKey('memo'));
    await tester.enterText(notes, 'Paper');
    await tester.tap(find.text('Choose yes or no'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yes').last);
    await tester.pumpAndSettle();
    expect(find.text('Paper'), findsOneWidget);
    expect(find.text('No personal data'), findsOneWidget);
    expect(find.text('Yes'), findsOneWidget);
    expect(find.text('Use Python default'), findsOneWidget);
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
  });
  testWidgets('validate locally, submit once, preserve values on failure', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(400, 900);
    addTearDown(tester.view.reset);
    final calls = <Node>[];
    final gate = Completer<String>();
    final endpoint = Uri.parse('https://example.org/api/estimate');
    await tester.pumpWidget(
      MaterialApp(
        theme: const SurfaceStyle({'radius': '13px', 'border': '2px'})
            .decorate(ThemeData(), false),
        home: Scaffold(
          body: SingleChildScrollView(
            child: ResponsiveGroup(
              horizontal: true,
              breakpoint: 600,
              gap: 12,
              children: [
                const Text('Quote'),
                PreviewForm(
                  {
                    'fields': [
                      {
                        'name': 'memo',
                        'type': 'str',
                        'label': 'Memo',
                        'required': true,
                      },
                      {
                        'name': 'qty',
                        'type': 'int',
                        'label': 'Count',
                        'required': false,
                      },
                      {
                        'name': 'tax',
                        'type': 'bool',
                        'label': 'Include tax',
                        'required': true,
                      },
                      {
                        'name': 'cost',
                        'type': 'int',
                        'control': 'currency',
                        'label': 'Cost',
                        'required': true,
                      },
                    ],
                    'button': 'Estimate',
                    'action': '/api/estimate',
                  },
                  endpoint: endpoint,
                  submit: (url, values) async {
                    expect(url, endpoint);
                    calls.add(values);
                    if (calls.length == 1) return gate.future;
                    throw const SocketException('PRIVATE');
                  },
                ),
              ],
            ),
          ),
        ),
      ),
    );
    final button = find.text('Estimate');
    final memo = find.byKey(const ValueKey('memo'));
    await tester.enterText(memo, 'Clay');
    await tester.enterText(find.byKey(const ValueKey('cost')), '1.25');
    expect(calls, isEmpty);
    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(find.text('Required'), findsOneWidget);
    final invalid = tester
        .widgetList<InputDecorator>(find.byType(InputDecorator))
        .singleWhere((field) => field.decoration.errorText == 'Required');
    for (final border in [
      invalid.decoration.errorBorder,
      invalid.decoration.focusedErrorBorder,
      invalid.decoration.disabledBorder,
    ]) {
      expect(
        (border! as OutlineInputBorder).borderRadius,
        BorderRadius.circular(13),
      );
    }
    expect(calls, isEmpty);
    await tester.tap(find.text('Choose yes or no'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('No').last);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.tap(button);
    await tester.pump();
    expect(calls, [
      {'memo': 'Clay', 'tax': false, 'cost': 125},
    ]);
    tester.view.physicalSize = const Size(900, 900);
    await tester.pumpAndSettle();
    expect(find.text('Clay'), findsOneWidget);
    expect(find.text('Checking…'), findsOneWidget);
    await tester.enterText(memo, 'Unsent');
    await tester.pump();
    expect(find.text('Clay'), findsOneWidget);
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
    gate.complete('Access denied.');
    await tester.pumpAndSettle();
    expect(find.text('Access denied.'), findsOneWidget);
    expect(find.text('Clay'), findsOneWidget);
    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(find.textContaining('Outcome unknown'), findsOneWidget);
    tester.view.physicalSize = const Size(400, 900);
    await tester.pumpAndSettle();
    expect(find.text('Clay'), findsOneWidget);
    expect(find.textContaining('Outcome unknown'), findsOneWidget);
    expect(find.textContaining('PRIVATE'), findsNothing);
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
    expect(calls.length, 2);
    await tester.tap(find.text('I checked the outcome'));
    await tester.pumpAndSettle();
    expect(calls.length, 2);
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNotNull,
    );
  });
  testWidgets(
    'feedback scrolls above the keyboard without losing input focus',
    (tester) async {
      tester.view.physicalSize = const Size(390, 640);
      tester.view.devicePixelRatio = 1;
      tester.view.viewInsets = const FakeViewPadding(bottom: 285);
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: Padding(
                padding: const EdgeInsets.only(top: 136),
                child: PreviewForm(
                  {
                    'fields': [
                      {
                        'name': 'memo',
                        'type': 'str',
                        'label': 'Memo',
                        'required': true,
                      },
                    ],
                    'button': 'Submit',
                    'action': '/api/entry',
                  },
                  endpoint: Uri.parse('https://example.org/api/entry'),
                  submit: (uri, body) async =>
                      'Entry rejected. Check the submitted values.',
                ),
              ),
            ),
          ),
        ),
      );
      await tester.enterText(find.byKey(const ValueKey('memo')), 'Paper');
      await tester.pumpAndSettle();
      await tester.tap(find.text('Submit'));
      await tester.pumpAndSettle();
      final feedback = find.textContaining('Entry rejected');
      expect(tester.getBottomLeft(feedback).dy, lessThanOrEqualTo(355.1));
      expect(
        tester
            .widget<EditableText>(find.byType(EditableText))
            .focusNode
            .hasFocus,
        isTrue,
      );
    },
  );
  test(
    'typed native values never round cents or overflow a portable integer',
    () {
      final cents = {'type': 'int', 'control': 'currency'};
      expect(fieldValue(cents, '-1.05'), -105);
      expect(() => fieldValue(cents, '1.055'), throwsFormatException);
      expect(
        () => fieldValue({'type': 'int'}, '9007199254740992'),
        throwsFormatException,
      );
      expect(() => fieldValue({'type': 'float'}, 'NaN'), throwsFormatException);
      expect(fieldValue({'type': 'float'}, '1.25'), 1.25);
      expect(fieldValue({'type': 'bool'}, ''), isNull);
    },
  );

  testWidgets('responsive arithmetic and collection state survive rotation', (
    tester,
  ) async {
    final directory = Directory.systemTemp.createTempSync();
    addTearDown(() => directory.deleteSync(recursive: true));
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(430, 1100);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      Surface({
        'title': 'Planning',
        'tokens': <String, dynamic>{},
        'root': {
          'kind': 'row',
          'children': [
            {
              'kind': 'calculation',
              'title': 'Print',
              'inputs': {
                'copies': {'label': 'Copies', 'min': 1, 'max': 9, 'initial': 3},
              },
              'outputs': {
                'Margin': ['*', 'copies', 18],
              },
            },
            {'kind': 'board', 'key': 'cards', 'items': []},
          ],
        },
      }, directory),
    );
    final state = tester.state(find.byType(Collection));
    await tester.tap(find.byType(Slider));
    await tester.pumpAndSettle();
    expect(find.text('Margin · 90'), findsOneWidget);
    tester.view.physicalSize = const Size(1100, 430);
    await tester.pumpAndSettle();
    expect(find.text('Margin · 90'), findsOneWidget);
    expect(tester.state(find.byType(Collection)), same(state));
  });
  const seed = [
    {'title': 'Initial', 'body': 'Text'},
  ];
  const first = '[{"title":"Orchard","body":"**Apricot**"}]';
  const second = '[{"title":"New","body":"_Pear_"}]';
  File notes() {
    final directory = Directory.systemTemp.createTempSync();
    addTearDown(() => directory.deleteSync(recursive: true));
    return File('${directory.path}/notes.json');
  }

  test('old list files survive replacement and stale writers cannot overwrite them', () async {
    final file = notes()..writeAsStringSync(first);
    final own = CollectionStore(file);
    final other = CollectionStore(file);
    expect(own.open('notebook', seed).single['body'], '**Apricot**');
    other.open('notebook', seed);
    final stale = other.commit(first);
    final newer = own.commit(second);
    await Future.wait([stale, newer]);
    await expectLater(other.commit(first), throwsA(isA<CollectionChanged>()));
    expect(file.readAsStringSync(), second);
    expect(
      CollectionStore(file).open('notebook', seed).single['body'],
      '_Pear_',
    );
    file.deleteSync();
    await expectLater(own.commit(first), throwsA(isA<CollectionChanged>()));
    expect(file.existsSync(), isFalse);
  });

  test('one winner when editors save a new notebook concurrently', () async {
    final file = notes();
    final a = CollectionStore(file)..open('notebook', seed);
    final b = CollectionStore(file)..open('notebook', seed);
    final write = a.commit(first);
    await expectLater(b.commit(second), throwsA(isA<CollectionChanged>()));
    await write;
    expect(file.readAsStringSync(), first);
    expect(file.parent.listSync().whereType<Directory>(), isEmpty);
  });

  test('incompatible data and linked records are preserved', () async {
    final file = notes();
    for (final data in [
      '{',
      '[]',
      'null',
      '[{"title":"Future","body":"Text","attachments":[]}]',
      '[{"title":1,"body":null}]',
    ]) {
      file.writeAsStringSync(data);
      final store = CollectionStore(file);
      expect(() => store.open('notebook', seed), throwsFormatException);
      await expectLater(store.commit(first), throwsStateError);
      expect(file.readAsStringSync(), data);
    }
    expect(
      () => decodeCollection(
        '[{"title":"Card","detail":"","x":101,"y":0}]',
        'board',
      ),
      throwsFormatException,
    );
    expect(
      () => decodeCollection(
        '[{"title":"Fern","photo":"fern.jpg","date":"2027-02-30"}]',
        'album',
      ),
      throwsFormatException,
    );
    if (!Platform.isWindows) {
      final target = File('${file.path}.copy')..writeAsStringSync(first);
      file.deleteSync();
      Link(file.path).createSync(target.path);
      expect(
        () => CollectionStore(file).open('notebook', seed),
        throwsA(isA<FileSystemException>()),
      );
      expect(target.readAsStringSync(), first);
    }
  });

  Widget pocket(File file) => Surface({
    'title': 'Pocket',
    'tokens': <String, dynamic>{},
    'root': {'kind': 'notebook', 'key': 'notes', 'items': seed},
  }, file.parent);

  Future<void> waitStatus(WidgetTester tester, String text) async {
    for (var i = 0; i < 100; i++) {
      await tester.pump();
      if (find.textContaining(text).evaluate().isNotEmpty) return;
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 10)),
      );
    }
    fail('Missing $text');
  }

  testWidgets('opening failure can be repaired without replacing user data', (
    tester,
  ) async {
    final file = notes()..writeAsStringSync('broken');
    await tester.pumpWidget(pocket(file));
    expect(find.textContaining('Cannot open local data'), findsOneWidget);
    expect(find.text('New note'), findsNothing);
    expect(file.readAsStringSync(), 'broken');
    file.writeAsStringSync(first);
    await tester.tap(find.text('Retry opening'));
    await tester.pumpAndSettle();
    expect(find.text('**Apricot**'), findsOneWidget);
  });

  testWidgets(
    'stale notebook keeps a selectable draft without overwriting disk',
    (tester) async {
      final file = notes()..writeAsStringSync(first);
      await tester.pumpWidget(pocket(file));
      file.writeAsStringSync(second);
      await tester.enterText(find.byType(TextField).last, 'Keep this draft');
      await waitStatus(tester, 'Changed in another window');
      expect(file.readAsStringSync(), second);
      expect(find.text('Retry save'), findsNothing);
      await tester.ensureVisible(find.text('View unsaved copy'));
      await tester.tap(find.text('View unsaved copy'));
      await tester.pumpAndSettle();
      expect(
        tester.widget<SelectableText>(find.byType(SelectableText)).data,
        contains('Keep this draft'),
      );
    },
  );

  testWidgets('failed write can retry the latest edit and reopen after undo', (
    tester,
  ) async {
    final file = notes()..writeAsStringSync(first);
    await tester.pumpWidget(pocket(file));
    final lock = Directory('${file.path}.lock')..createSync();
    final body = find.byType(TextField).last;
    await tester.enterText(body, 'Cherry');
    await waitStatus(tester, 'Could not save');
    expect(file.readAsStringSync(), first);
    lock.deleteSync();
    await tester.ensureVisible(find.text('Retry save'));
    await tester.tap(find.text('Retry save'));
    await waitStatus(tester, 'Saved on this device');
    expect(file.readAsStringSync(), contains('Cherry'));
    for (final edit in ['Pl', 'Plu', 'Plum']) {
      await tester.enterText(body, edit);
    }
    await waitStatus(tester, 'Saved on this device');
    expect(file.readAsStringSync(), contains('Plum'));
    await tester.ensureVisible(find.byTooltip('Undo'));
    await tester.tap(find.byTooltip('Undo'));
    await waitStatus(tester, 'Saved on this device');
    expect(CollectionStore(file).open('notebook', seed).single['body'], 'Pl');
  });
  testWidgets('notebook shortcuts, resizing and reversible deletion', (
    tester,
  ) async {
    final file = notes()..writeAsStringSync(first);
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1100, 800);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(pocket(file));
    Future<void> shortcut(LogicalKeyboardKey key) async {
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(key);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pumpAndSettle();
    }

    Future<void> press(Finder target) async {
      await tester.ensureVisible(target);
      await tester.tap(target);
      await tester.pumpAndSettle();
    }

    final body = find.byType(TextField).last;
    expect(find.byType(ListTile), findsOneWidget);
    await tester.enterText(body, 'Pear tree');
    final field = tester.widget<TextField>(body);
    field.controller!.selection = const TextSelection(
      baseOffset: 0,
      extentOffset: 4,
    );
    await shortcut(LogicalKeyboardKey.keyB);
    expect(field.controller!.text, '**Pear** tree');
    expect(find.text('2 words'), findsOneWidget);
    tester.view.physicalSize = const Size(360, 740);
    await tester.pumpAndSettle();
    expect(find.byType(ChoiceChip), findsOneWidget);
    expect(field.focusNode!.hasFocus, isTrue);
    await shortcut(LogicalKeyboardKey.keyB);
    expect(field.controller!.text, 'Pear tree');
    await shortcut(LogicalKeyboardKey.keyF);
    final search = find.byType(TextField).first;
    expect(tester.widget<TextField>(search).focusNode!.hasFocus, isTrue);
    await tester.enterText(search, 'plum');
    await tester.pumpAndSettle();
    expect(find.text('No matching notes'), findsOneWidget);
    await shortcut(LogicalKeyboardKey.keyN);
    expect(find.text('2 notes'), findsOneWidget);
    await tester.enterText(body, 'Plum');
    await press(find.byTooltip('Delete note'));
    await press(find.text('Cancel'));
    expect(field.controller!.text, 'Plum');
    await press(find.byTooltip('Delete note'));
    await press(find.text('Delete'));
    expect(field.controller!.text, 'Pear tree');
    await press(find.byTooltip('Undo'));
    expect(field.controller!.text, 'Plum');
    await press(find.byTooltip('Redo'));
    expect(field.controller!.text, 'Pear tree');
    await waitStatus(tester, 'Saved on this device');
    expect(
      CollectionStore(file).open('notebook', seed).single['body'],
      'Pear tree',
    );
  });
  for (final platform in [TargetPlatform.linux, TargetPlatform.android]) {
    for (final index in [1, 2]) {
      testWidgets(
        'field $index undo stays within the selected note on $platform',
        (tester) async {
          final file = notes()
            ..writeAsStringSync(
              '[{"title":"A","body":"Alpha"},{"title":"B","body":"Beta"}]',
            );
          await tester.pumpWidget(pocket(file));
          final input = find.byType(TextField).at(index);
          await tester.enterText(input, 'Private edit');
          await tester.pump(const Duration(seconds: 1));
          await waitStatus(tester, 'Saved on this device');
          await tester.tap(find.text('B'));
          await tester.pumpAndSettle();
          await tester.tap(input);
          await tester.pump(const Duration(seconds: 1));
          await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
          await tester.sendKeyEvent(LogicalKeyboardKey.keyZ);
          await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
          await tester.pumpAndSettle();
          await waitStatus(tester, 'Saved on this device');
          expect(CollectionStore(file).open('notebook', seed).last, {
            'title': 'B',
            'body': 'Beta',
          });
        },
        variant: TargetPlatformVariant.only(platform),
      );
    }
  }
  testWidgets('reading shortcuts and deletion survive a burst of typing', (
    tester,
  ) async {
    final file = notes()
      ..writeAsStringSync(
        '[{"title":"A","body":"Alpha"},{"title":"B","body":"Beta"}]',
      );
    await tester.pumpWidget(pocket(file));
    final body = find.byType(TextField).last;
    await tester.tap(body);
    await tester.tap(find.text('Read'));
    await tester.pumpAndSettle();
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyF);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(
      tester
          .widget<TextField>(find.byType(TextField).first)
          .focusNode!
          .hasFocus,
      isTrue,
    );
    await tester.tap(find.byTooltip('Delete note'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete'));
    await tester.pumpAndSettle();
    for (var i = 1; i <= 65; i++) {
      await tester.enterText(body, 'Beta${'x' * i}');
      await tester.pump();
    }
    for (var i = 0; i < 2; i++) {
      await tester.tap(find.byTooltip('Undo'));
      await tester.pumpAndSettle();
    }
    await waitStatus(tester, 'Saved on this device');
    expect(CollectionStore(file).open('notebook', seed).first['body'], 'Alpha');
    expect(tester.widget<TextField>(body).controller!.text, 'Alpha');
  });
  for (final platform in [TargetPlatform.linux, TargetPlatform.android]) {
    testWidgets('new notes take keyboard input twice on $platform', (
      tester,
    ) async {
      final file = notes();
      await tester.pumpWidget(pocket(file));
      await tester.tap(find.byType(TextField).last);
      await tester.pumpAndSettle();
      for (var i = 0; i < 2; i++) {
        await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
        await tester.sendKeyEvent(LogicalKeyboardKey.keyN);
        await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
        await tester.pumpAndSettle();
        expect(tester.testTextInput.hasAnyClients, isTrue);
        tester.testTextInput.enterText('Title $i');
        await tester.pumpAndSettle();
        await waitStatus(tester, 'Saved on this device');
        expect(
          CollectionStore(file).open('notebook', seed).first['title'],
          'Title $i',
        );
      }
    }, variant: TargetPlatformVariant.only(platform));
  }
  testWidgets('undo after a cancelled typing burst keeps the input channel', (
    tester,
  ) async {
    final file = notes();
    await tester.pumpWidget(pocket(file));
    final body = find.byType(TextField).last;
    for (final value in ['Textx', 'Text']) {
      await tester.enterText(body, value);
      await tester.pump();
    }
    expect(
      tester
          .widget<IconButton>(find.widgetWithIcon(IconButton, Icons.undo))
          .onPressed,
      isNull,
    );
    await tester.enterText(body, 'Texty');
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Undo'));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(body).controller!.text, 'Text');
    expect(tester.testTextInput.hasAnyClients, isTrue);
    tester.testTextInput.enterText('Fresh');
    await tester.pumpAndSettle();
    await waitStatus(tester, 'Saved on this device');
    expect(
      tester
          .widget<IconButton>(find.widgetWithIcon(IconButton, Icons.redo))
          .onPressed,
      isNull,
    );
    expect(
      CollectionStore(file).open('notebook', seed).single['body'],
      'Fresh',
    );
  }, variant: TargetPlatformVariant.only(TargetPlatform.android));
  testWidgets('mouse note selection keeps input and shortcuts active', (
    tester,
  ) async {
    final file = notes()
      ..writeAsStringSync(
        '[{"title":"A","body":"Alpha"},{"title":"B","body":"Beta"}]',
      );
    await tester.pumpWidget(pocket(file));
    final fields = find.byType(TextField);
    await tester.tap(fields.last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('B'), kind: PointerDeviceKind.mouse);
    await tester.pumpAndSettle();
    expect(tester.testTextInput.hasAnyClients, isTrue);
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyF);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(fields.first).focusNode!.hasFocus, isTrue);
  }, variant: TargetPlatformVariant.only(TargetPlatform.linux));
  testWidgets('story buttons, arrows and narrow layouts use the same issue', (
    tester,
  ) async {
    final directory = notes().parent;
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1110, 800);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      Surface({
        'title': 'Issue',
        'tokens': <String, dynamic>{},
        'root': {
          'kind': 'story',
          'items': [
            {
              'title': 'Day',
              'alt': 'Orange sun',
              'paragraphs': ['Light'],
            },
            {
              'title': 'Night',
              'alt': 'Green disc',
              'paragraphs': ['Dark'],
            },
          ],
        },
      }, directory),
    );
    expect(find.text('Day'), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
    await tester.pumpAndSettle();
    expect(find.text('Night'), findsOneWidget);
    expect(find.bySemanticsLabel('Green disc'), findsOneWidget);
    expect(
      tester.getSemantics(find.text('02   Night')),
      isSemantics(label: '02   Night', isButton: true, isSelected: true),
    );
    expect(
      tester.getSemantics(find.text('Night')),
      isSemantics(label: 'Night', isHeader: true, isLiveRegion: true),
    );
    tester.view.physicalSize = const Size(350, 690);
    await tester.pumpAndSettle();
    expect(find.text('Night'), findsOneWidget);
    await tester.tap(find.text('01   Day'));
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Orange sun'), findsOneWidget);
    expect(directory.listSync(), isEmpty);
  });
  test('readings retain only finite values and an optional CPU count', () {
    expect(decodeReading('{"value":2.75,"cpus":3,"private":"not retained"}'), (
      value: 2.75,
      cpus: 3,
    ));
    expect(decodeReading('{"value":2}'), (value: 2.0, cpus: null));
    for (final raw in [
      '{}',
      'null',
      '{"value":1e999}',
      '{"value":true}',
      '{"value":0,"cpus":0}',
      '{"value":0,"cpus":"3"}',
    ]) {
      expect(() => decodeReading(raw), throwsFormatException);
    }
  });
  Widget monitor(Future<Reading> Function(Uri, HttpClient) read) => MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: LiveFeed(
          Uri.parse('https://example.test/api/sample'),
          'units',
          accent: Colors.green,
          read: read,
        ),
      ),
    ),
  );
  testWidgets('a paused feed ignores a late reply and resumes once', (
    tester,
  ) async {
    final lateReply = Completer<Reading>();
    var count = 0;
    await tester.pumpWidget(
      monitor((_, _) async {
        if (++count == 1) return lateReply.future;
        return (value: 3.0, cpus: 4);
      }),
    );
    await tester.tap(find.text('Pause'));
    lateReply.complete((value: 91.0, cpus: 8));
    await tester.pump(const Duration(seconds: 10));
    expect(count, 1);
    expect(find.text('Paused'), findsOneWidget);
    await tester.tap(find.text('Resume'));
    await tester.pumpAndSettle();
    expect(find.text('3.00'), findsOneWidget);
    expect(find.text('1 / 60 samples'), findsOneWidget);
    expect(count, 2);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    await tester.pump(const Duration(seconds: 12));
    expect(count, 2);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(count, 3);
    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('reconnect backs off, stops for denial and bounds history', (
    tester,
  ) async {
    var count = 0;
    await tester.pumpWidget(
      monitor((_, _) async {
        if (++count == 1) {
          throw const HandshakeException(
            'Connection terminated during handshake',
          );
        }
        if (count < 5) throw const SocketException('not public');
        if (count == 5) throw const FeedStopped('Access denied');
        return (value: count.toDouble(), cpus: null);
      }),
    );
    await tester.pump();
    expect(find.text('Reconnecting…'), findsOneWidget);
    for (final seconds in [2, 4, 8, 8]) {
      final before = count;
      await tester.pump(Duration(milliseconds: seconds * 1000 - 1));
      expect(count, before);
      await tester.pump(const Duration(milliseconds: 1));
      expect(count, before + 1);
    }
    await tester.pump(const Duration(seconds: 20));
    expect(count, 5);
    expect(find.text('Access denied'), findsOneWidget);
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    for (var i = 0; i < 60; i++) {
      await tester.pump(const Duration(seconds: 1));
    }
    await tester.pump();
    expect(find.text('60 / 60 samples'), findsOneWidget);
    expect(find.text('Low 7.00   High 66.00'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
  test('adaptive monitoring rounds up without overflowing', () {
    expect(feedCeiling([]), 5);
    expect(feedCeiling([-1, 2.5, 5]), 5);
    expect(feedCeiling([5.01, 10]), 10);
    expect(feedCeiling([10.01]), 20);
    expect(feedCeiling([double.maxFinite]), double.maxFinite);
  });
}
