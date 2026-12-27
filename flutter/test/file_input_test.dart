import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('file picker is local, bounded and clears after each attempt', (
    tester,
  ) async {
    final submissions = <Map<String, dynamic>>[];
    int picked = 0;
    Widget form({bool inert = false}) => MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: HugForm(
            inert: inert,
            form: const {
              'id': 'measure',
              'title': 'Measure',
              'button': 'Submit',
              'fields': [
                {
                  'name': 'file',
                  'label': 'Image',
                  'kind': 'file',
                  'required': true,
                  'max_bytes': 3,
                  'accept': 'image/png',
                },
                {'name': 'caption', 'kind': 'str', 'label': 'Caption'},
              ],
            },
            chooseFile: (limit, type) async {
              expect(limit, 3);
              expect(type, 'image/png');
              picked++;
              if (picked == 1) return null;
              if (picked == 2) return Uint8List(4);
              return Uint8List.fromList([0, 1, 255]);
            },
            submit: (inputs) async {
              submissions.add({...inputs});
              return {
                'errors': {'file': 'Try another image.'},
              };
            },
          ),
        ),
      ),
    );

    Future<void> press(String text) async {
      await tester.tap(find.text(text));
      await tester.pumpAndSettle();
    }

    await tester.pumpWidget(form(inert: true));
    await press('Choose file');
    expect(picked, 0);
    await tester.pumpWidget(form());
    await tester.enterText(find.byType(TextField), 'Keep');
    await press('Choose file');
    expect(find.text('No file selected.'), findsOneWidget);
    await press('Choose file');
    expect(find.textContaining('at most 3'), findsOneWidget);
    await press('Choose file');
    expect(find.textContaining('Selected 3 bytes'), findsOneWidget);
    await press('Clear');
    expect(find.text('No file selected.'), findsOneWidget);
    await press('Choose file');
    expect(submissions, isEmpty);
    await press('Submit');
    expect(submissions.single, {
      'file': {'base64': 'AAH/'},
      'caption': 'Keep',
    });
    expect(find.text('Try another image.'), findsOneWidget);
    expect(find.text('Clear'), findsNothing);
    await press('Submit');
    expect(submissions.last, {'caption': 'Keep'});
  });
}
