import 'package:flutter_test/flutter_test.dart';
import 'package:hug_client/client.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('local drag commits once, then stops painting on disposal', (
    tester,
  ) async {
    final commits = <Projection>[];
    final strip = factories['studio.meter']!({'level': 50}, [], commits.add);
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: strip)));
    final slider = find.byType(Slider);
    final drag = await tester.startGesture(tester.getCenter(slider));
    for (int i = 0; i < 30; i++) {
      await drag.moveBy(const Offset(5, 0));
      await tester.pump(const Duration(milliseconds: 8));
    }
    expect(commits, isEmpty);
    await drag.up();
    await tester.pump();
    expect(commits.single['level'], greaterThan(50));
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump(const Duration(seconds: 2));
    expect(tester.takeException(), isNull);
    expect(tester.binding.transientCallbackCount, 0);
  });
}
