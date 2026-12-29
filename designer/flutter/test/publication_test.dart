import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('Edit, reopen and require fresh trust for every export', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1200, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final requests = <Data>[];
    String text = 'Coast';
    Future<Data> request(Data data) async {
      requests.add(data);
      if (data['op'] == 'save') text = data['changes']['1'];
      if (data['op'] == 'export')
        return {'ok': false, 'error': 'Source changed'};
      return {
        'ok': true,
        'result': {
          'revision': text,
          'rows': [
            {
              'path': '/',
              'mode': 'static',
              'reason': '',
              'fields': [
                {'key': '1', 'kind': 'heading', 'text': text},
              ],
            },
          ],
        },
      };
    }

    await tester.pumpWidget(Studio(request: request, publication: true));
    await tester.pumpAndSettle();
    expect(requests.single['op'], 'open');
    final export = find.widgetWithText(FilledButton, 'Export static website');
    expect(tester.widget<FilledButton>(export).onPressed, isNull);
    await tester.enterText(find.byType(TextFormField).first, 'Shore');
    await tester.pump();
    expect(find.text('Shore'), findsNWidgets(2));
    await tester.tap(find.text('Save changes'));
    await tester.pumpAndSettle();
    expect(text, 'Shore');
    await tester.tap(find.text('Reopen'));
    await tester.pumpAndSettle();
    expect(find.text('Shore'), findsNWidgets(2));
    await tester.tap(find.textContaining('I trust'));
    await tester.pumpAndSettle();
    await tester.tap(export);
    await tester.pumpAndSettle();
    expect(requests.last['trusted'], isTrue);
    expect(requests.last['revision'], 'Shore');
    expect(find.text('Source changed'), findsOneWidget);
    expect(tester.widget<FilledButton>(export).onPressed, isNull);
  });
}
