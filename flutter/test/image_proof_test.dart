import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const dot =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNQcGgAAAFkAOHHE8n2AAAAAElFTkSuQmCC';

Widget app(
  List<String> thumbnails,
  List<String> calls, {
  bool table = false,
  String label = 'Proof and Python',
}) => MaterialApp(
  home: Scaffold(
    body: SingleChildScrollView(
      child: HugForm(
        form: {
          'id': 'proof',
          'title': 'Compare',
          'result_label': label,
          'result_hint': 'Count by color',
          'wrap_result': false,
          'fields': const [
            {'name': 'crop', 'label': 'Crop', 'kind': 'str'},
          ],
        },
        submit: (values) async {
          calls.add(values['crop']);
          return {
            'result': table ? 'Two jars' : 'print(image.size)',
            if (table)
              'records': {
                'columns': ['Shade', 'Count'],
                'rows': [
                  ['amber', '2'],
                ],
              },
            'images': [
              for (final (index, png) in thumbnails.indexed)
                {'label': 'Version $index', 'text': '1 × 1 · RGB', 'png': png},
            ],
          };
        },
      ),
    ),
  ),
);

void main() {
  final compare = find.widgetWithText(FilledButton, 'Compare');
  testWidgets('Reflow keeps both images and text without another call', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(850, 950);
    addTearDown(t.view.reset);
    final calls = <String>[];
    await t.pumpWidget(app([dot, dot, dot], calls));
    expect(find.byType(Image), findsNothing);
    await t.tap(compare);
    await t.pumpAndSettle();
    final images = find.byType(Image);
    expect(images, findsNWidgets(2));
    final disclosure = find.bySemanticsLabel('Proof and Python');
    expect(
      t.getSemantics(disclosure),
      isSemantics(isButton: true, hasTapAction: true),
    );
    expect(t.widget<Image>(images.first).semanticLabel, 'Version 0');
    expect(t.widget<Image>(images.last).semanticLabel, 'Version 1');
    expect(t.getTopLeft(images.first).dy, t.getTopLeft(images.last).dy);
    t.view.physicalSize = const Size(350, 1050);
    await t.pumpAndSettle();
    expect(
      t.getTopLeft(images.last).dy,
      greaterThan(t.getBottomLeft(images.first).dy),
    );
    await t.tap(find.text('Proof and Python'));
    await t.pumpAndSettle();
    expect(find.text('Proof and Python'), findsOneWidget);
    expect(find.text('print(image.size)'), findsOneWidget);
    await t.enterText(find.byType(TextField), 'change');
    await t.pumpAndSettle();
    expect(images, findsNothing);
    expect(calls, ['']);
  });

  Future<void> checkTableHeading(
    WidgetTester t, {
    required bool withImages,
  }) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(320, 1200);
    addTearDown(t.view.reset);
    const label = 'Shelf <A> inventory by color for the month of June';
    final calls = <String>[];
    await t.pumpWidget(
      app(withImages ? [dot, dot] : [], calls, table: true, label: label),
    );
    await t.tap(compare);
    await t.pumpAndSettle();

    final heading = find.text(label);
    expect(heading, findsOneWidget);
    expect(t.getSemantics(heading), isSemantics(isHeader: true));
    expect(find.text('Count by color'), findsOneWidget);
    expect(find.text('Two jars'), findsOneWidget);
    expect(find.text('amber'), findsOneWidget);
    expect(find.text('2'), findsOneWidget);
    expect(find.byType(Image), findsNWidgets(withImages ? 2 : 0));
    if (withImages) {
      expect(
        t.getBottomLeft(heading).dy,
        lessThan(t.getTopLeft(find.byType(Image).first).dy),
      );
    }

    t.view.physicalSize = const Size(850, 950);
    await t.pumpAndSettle();
    expect(heading, findsOneWidget);
    expect(find.bySemanticsLabel('Shade, amber'), findsOneWidget);
    expect(calls, ['']);
  }

  testWidgets(
    'Table heading with no images',
    (t) => checkTableHeading(t, withImages: false),
  );
  testWidgets(
    'Table heading with two images',
    (t) => checkTableHeading(t, withImages: true),
  );

  testWidgets('Malformed and oversized previews leave selectable text', (
    t,
  ) async {
    await t.pumpWidget(app(['!', 'a' * 1398108], []));
    await t.tap(compare);
    await t.pumpAndSettle();
    expect(find.byType(Image), findsNothing);
    expect(find.text('Proof and Python'), findsOneWidget);
    expect(find.text('print(image.size)'), findsOneWidget);
  });
}
