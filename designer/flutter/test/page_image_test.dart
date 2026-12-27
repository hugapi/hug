import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

const project = {
  'targets': [
    {
      'name': 'gallery',
      'file': 'app.py',
      'target': 3,
      'surfaces': ['page'],
    },
  ],
};
const page = {
  'revision': 'saved',
  'name': 'gallery',
  'settings': 'app.py',
  'asset_prefixes': ['/media'],
  'local_png_preview': true,
  'page': {
    'name': 'gallery',
    'route': '/',
    'root': {
      'kind': 'column',
      'children': [
        {
          'kind': 'image',
          'properties': {
            'path': {'value': '/media/plan.png'},
            'alt': {'value': 'Saved plan'},
          },
        },
      ],
    },
  },
};
const preview = 'Preview saved PNG';

Future<void> tap(WidgetTester t, String text) async {
  final finder = find.text(text);
  await t.ensureVisible(finder);
  await t.pumpAndSettle();
  await t.tap(finder);
  await t.pumpAndSettle();
}

Future<void> open(
  WidgetTester t,
  Request preview, {
  bool supported = true,
}) async {
  Future<Data> request(Data message) async => switch (message['op']) {
    'actors' => project,
    'open' => {...page, 'local_png_preview': supported},
    'image_preview' => await preview(message),
    _ => throw StateError('Unexpected operation'),
  };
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
  await tap(t, 'Edit image');
}

Finder field(String name) =>
    find.ancestor(of: find.text(name), matching: find.byType(TextFormField));

void main() {
  testWidgets(
    'only the saved selection can be read and a denial keeps the draft',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(342, 740);
      addTearDown(t.view.resetDevicePixelRatio);
      addTearDown(t.view.resetPhysicalSize);
      final reads = <Data>[];
      await open(t, (message) async {
        reads.add(message);
        throw const FormatException('The source changed. Reopen this page.');
      });
      expect(reads, isEmpty);
      expect(
        find.textContaining('Preview reads /media/plan.png'),
        findsOneWidget,
      );
      await t.enterText(field('PNG path'), 'other.png');
      await t.pumpAndSettle();
      expect(find.text(preview), findsNothing);
      await t.enterText(field('PNG path'), 'plan.png');
      await t.enterText(field('Text alternative'), 'Draft plan');
      await t.pumpAndSettle();
      expect(reads, isEmpty);
      await tap(t, preview);
      expect(reads.single, {
        'op': 'image_preview',
        'target': 3,
        'revision': 'saved',
        'path': [0],
      });
      expect(find.textContaining('The source changed'), findsOneWidget);
      await tap(t, 'Close preview');
      expect(find.text('Draft plan'), findsOneWidget);
      await tap(t, 'Cancel');
      await tap(t, 'Discard');
      await tap(t, 'Edit image');
      expect(find.byType(AlertDialog), findsNothing);
      expect(reads, hasLength(1));
    },
  );

  testWidgets(
    'closed dialog ignores a late reply and malformed data stays private',
    (t) async {
      final pending = Completer<Data>();
      var reads = 0;
      await open(
        t,
        (message) => ++reads == 1
            ? pending.future
            : Future.value({
                'width': 2,
                'height': 2,
                'rgba': 'malformed-private-data',
              }),
      );
      await t.ensureVisible(find.text(preview));
      await t.pumpAndSettle();
      await t.tap(find.text(preview));
      await t.pump();
      await t.pump(const Duration(milliseconds: 400));
      expect(reads, 1);
      await t.tap(find.text('Close preview'));
      await t.pumpAndSettle();
      pending.complete({'width': 1, 'height': 1, 'rgba': 'AAAA/w=='});
      await t.pumpAndSettle();
      expect(find.byType(RawImage), findsNothing);
      expect(t.takeException(), isNull);
      await tap(t, preview);
      expect(find.textContaining('could not display'), findsOneWidget);
      expect(find.textContaining('private-data'), findsNothing);
      expect(reads, 2);
    },
  );

  testWidgets('unsupported host still allows editing without a file read', (
    t,
  ) async {
    await open(t, (_) => throw StateError('Unexpected read'), supported: false);
    expect(find.textContaining('Linux or macOS'), findsOneWidget);
    expect(find.text(preview), findsNothing);
    expect(field('PNG path'), findsOneWidget);
  });
}
