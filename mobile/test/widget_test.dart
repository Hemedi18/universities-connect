import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:uconnect/api.dart';
import 'package:uconnect/main.dart';

final sample = <String, dynamic>{
  'id': 1,
  'title': 'Samsung Galaxy A15',
  'price': 125000,
  'stock': 4,
  'minimum': 1,
  'condition': 'used',
  'available': true,
  'status': 'active',
  'area': 'Kariakoo, Dar es Salaam',
  'shop': 'Simu House',
  'seller': 20,
  'verified': true,
  'phone': '255712345678',
  'meeting': 'Sokoni',
  'category': 1,
  'photos': <String>[],
  'description': '128 GB',
  'url': 'https://uconnect.edusphere.co.tz/item/1/',
};

class CatalogApi extends Api {
  final saved = <int>{};
  final sent = <Data>[];
  @override
  Future<void> restore() async {}
  @override
  Future<Data> call(
    String path, {
    Data? form,
    List<Uint8List> photos = const [],
  }) async {
    final uri = Uri.parse(path);
    switch (uri.path) {
      case 'session/':
        return {
          'saved': [],
          'user': {
            'id': 7,
            'name': 'Amani',
            'phone': '0712345678',
            'shop': 'Amani',
          },
        };
      case 'categories/':
        return {
          'results': [
            {'name': 'Simu', 'id': 1},
            {'name': 'Viatu', 'id': 2},
            {'name': 'Kompyuta', 'id': 3},
          ],
        };
      case 'business/manage/':
      case 'business/sell/':
      case 'item/':
        return {
          'results': List.generate(
            12,
            (i) => <String, dynamic>{
              ...sample,
              'id': i + 1,
              'title': i == 0 ? sample['title'] : 'Bidhaa ${i + 1}',
            },
          ),
        };
      case 'saved/':
      case 'saved/1/':
        if (form != null) {
          if (form['save']) {
            saved.add(form['item']);
          } else {
            saved.remove(form['item']);
          }
          return {'saved': saved.toList()};
        }
        return {
          'results': saved
              .map((id) => <String, dynamic>{...sample, 'id': id})
              .toList(),
        };
      case 'item/1/':
        return sample;
      case 'shops/':
        return {
          'results': [
            {
              'id': 20,
              'name': 'Simu House',
              'area': 'Kariakoo',
              'count': 4,
              'photos': [],
            },
          ],
        };
      case 'chat/inbox/':
        return {'results': []};
      case 'chat/20/':
        if (form == null) return {'results': [], 'pending': [], 'more': false};
        sent.add(form);
        return {
          'id': 1,
          'mine': true,
          'body': form['body'],
          'time': '2026-01-15T08:55:00Z',
        };
      case 'checkout/':
      case 'orders/':
      case 'orders/seller/':
        if (form == null) return {'results': []};
        sent.add(form);
        return {'number': 'UC123'};
      default:
        throw StateError(path);
    }
  }
}

Future<void> browse(WidgetTester tester, Size size, {bool full = false}) async {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = size;
  final api = CatalogApi();
  final market = Market(api);
  await market.start();
  await tester.pumpWidget(UConnect(key: UniqueKey(), market: market));
  Future<void> settle() async {
    await tester.pumpAndSettle();
    final error = tester.takeException();
    if (error != null) throw StateError(error.toString());
  }

  void visible(String value) {
    if (find.text(value).evaluate().isEmpty) {
      throw StateError('Missing $value at $size');
    }
  }

  Future<void> tap(Finder f) async {
    await tester.tap(f.first);
    await settle();
  }

  await settle();
  visible('Samsung Galaxy A15');
  visible('TSh 125,000');
  visible('Kariakoo, Dar es Salaam');
  visible('Simu House');
  visible('Imetumika');
  await tap(find.byTooltip('Badili mpangilio'));
  visible('Zipo 4  ·  Angalau 1');
  await tap(find.byTooltip('Hifadhi'));
  await tap(find.text('Hifadhi'));
  visible('Samsung Galaxy A15');
  await tap(find.text('Maduka'));
  visible('Simu House');
  await tap(find.text('Bidhaa'));
  await tap(find.text('Samsung Galaxy A15'));
  visible('WhatsApp');
  visible('Ujumbe');
  visible('128 GB');
  if (full) {
    await tap(find.text('Ujumbe'));
    if (api.sent.isNotEmpty) throw StateError('Draft was sent without consent');
    await tap(find.byTooltip('Tuma'));
    if (api.sent.single['item'] != 1) throw StateError('Missing item');
    await tester.pageBack();
    await settle();
    await tester.ensureVisible(find.text('Agiza · Lipa ukipokea'));
    await settle();
    await tap(find.text('Agiza · Lipa ukipokea'));
    await tap(find.text('Weka oda · TSh 125,000'));
    if (api.sent.last['method'] != 'pickup' ||
        api.sent.last['price'] != 125000) {
      throw StateError('Wrong order');
    }
    await tester.pageBack();
    await settle();
    await tap(find.text('Uza'));
    await tap(find.text('Ongeza bidhaa'));
    visible('Bei (TSh)');
    visible('Jina la bidhaa');
  }
  await tester.pumpWidget(const SizedBox.shrink());
  await settle();
  tester.view.resetPhysicalSize();
  tester.view.resetDevicePixelRatio();
}

void main() {
  test('Tanzania price and time', () {
    expect(money(1250000), 'TSh 1,250,000');
    expect(shortTime('2026-02-01T22:01:00Z'), '2/2  01:01');
  });
  for (final size in const [
    Size(320, 640),
    Size(360, 800),
    Size(412, 870),
    Size(800, 1024),
  ]) {
    testWidgets(
      'Catalog and contact at $size',
      (tester) => browse(tester, size, full: size.width == 360),
    );
  }
}
