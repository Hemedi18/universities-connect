import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data' show BytesBuilder;
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

typedef Data = Map<String, dynamic>;
List<Data> rows(dynamic data) => (data as List? ?? const []).cast<Data>();

class ApiError implements Exception {
  final String message;
  final int status;
  const ApiError(this.message, [this.status = 0]);
  @override
  String toString() => message;
}

class Device {
  static const channel = MethodChannel('tz.co.edusphere.uconnect/device');
  static Future<bool> open(String url) async =>
      await channel.invokeMethod<bool>('open', url) ?? false;
  static Future<Uint8List?> photo() => channel.invokeMethod<Uint8List>('photo');
}

class Api {
  static const base = String.fromEnvironment(
    'API_BASE',
    defaultValue: 'https://uconnect.edusphere.co.tz/api/v1/',
  );
  final Uri root = Uri.parse(base.endsWith('/') ? base : '$base/');
  final _http = HttpClient()..connectionTimeout = const Duration(seconds: 12);
  final _cookies = <String, String>{};
  String _csrf = '';

  Future<void> restore() async {
    final raw = await Device.channel.invokeMethod<String>('load', root.origin);
    if (raw != null && raw.isNotEmpty) {
      _cookies.addAll(Map<String, String>.from(jsonDecode(raw)));
    }
  }

  Future<Data> call(
    String path, {
    Data? form,
    List<Uint8List> photos = const [],
  }) async {
    try {
      return await _send(
        path,
        form,
        photos,
      ).timeout(Duration(seconds: photos.isEmpty ? 25 : 90));
    } on TimeoutException {
      throw const ApiError(
        'Mtandao ni wa polepole. Angalia kama ombi limefanikiwa kabla ya kurudia.',
      );
    } on IOException {
      throw const ApiError(
        'Imeshindikana kuunganisha. Kagua mtandao kisha ujaribu tena.',
      );
    } on FormatException {
      throw const ApiError('Huduma ya U-Connect haipatikani kwa sasa.');
    }
  }

  Future<Data> _send(String path, Data? form, List<Uint8List> photos) async {
    final uri = root.resolve(path);
    if (uri.origin != root.origin ||
        !uri.path.startsWith(root.path) ||
        (!kDebugMode &&
            root.scheme != 'https' &&
            root.origin != 'http://127.0.0.1:8000')) {
      throw const ApiError('Anwani ya huduma si sahihi.');
    }
    final request = await _http.openUrl(form == null ? 'GET' : 'POST', uri);
    request.followRedirects = false;
    request.headers.set('Accept', 'application/json');
    request.headers.set('Accept-Language', 'sw');
    for (final entry in _cookies.entries) {
      request.cookies.add(Cookie(entry.key, entry.value));
    }
    if (form != null) {
      request.headers.set('Origin', root.origin);
      request.headers.set('X-CSRFToken', _csrf);
      if (photos.isEmpty) {
        request.headers.contentType = ContentType.json;
        request.add(utf8.encode(jsonEncode(form)));
      } else {
        final boundary =
            'uc${DateTime.now().microsecondsSinceEpoch}${Random().nextInt(99999999)}';
        request.headers.set(
          'Content-Type',
          'multipart/form-data; boundary=$boundary',
        );
        final data = BytesBuilder(copy: false);
        void add(String value) => data.add(utf8.encode(value));
        for (final field in form.entries) {
          add(
            '--$boundary\r\nContent-Disposition: form-data; name="${field.key}"\r\n\r\n${field.value}\r\n',
          );
        }
        for (var i = 0; i < photos.length; i++) {
          final bytes = photos[i];
          final type = bytes.isNotEmpty && bytes.first == 0x89
              ? 'png'
              : bytes.isNotEmpty && bytes.first == 0x52
              ? 'webp'
              : 'jpeg';
          add(
            '--$boundary\r\nContent-Disposition: form-data; name="media_files"; filename="photo$i.$type"\r\nContent-Type: image/$type\r\n\r\n',
          );
          data.add(photos[i]);
          add('\r\n');
        }
        add('--$boundary--\r\n');
        request.contentLength = data.length;
        request.add(data.takeBytes());
      }
    }
    final response = await request.close();
    var changed = false;
    for (final cookie in response.cookies) {
      if (!['sessionid', 'csrftoken'].contains(cookie.name)) continue;
      if (cookie.value.isEmpty || cookie.maxAge == 0) {
        _cookies.remove(cookie.name);
      } else {
        _cookies[cookie.name] = cookie.value;
      }
      changed = true;
    }
    if (changed) {
      await Device.channel.invokeMethod('store', [
        root.origin,
        jsonEncode(_cookies),
      ]);
    }
    final raw = await response.transform(utf8.decoder).join();
    final code = response.statusCode;
    if (response.headers.contentType?.mimeType != 'application/json') {
      if (code == 403) {
        throw const ApiError('Fungua app tena ili kuendelea.', 403);
      }
      throw ApiError('Huduma ya U-Connect haijapatikana ($code).', code);
    }
    final json = jsonDecode(raw) as Data;
    if (code != 200) throw ApiError(json['error'] ?? 'Jaribu tena.', code);
    _csrf = json['csrf'] ?? _csrf;
    return json;
  }
}

class Market extends ChangeNotifier {
  final Api api;
  Market(this.api);
  Data? user;
  List<Data> categories = [];
  Set<int> saved = {};
  final saving = <int>{};
  bool ready = false;
  String? failure;
  int revision = 0;

  Future<void> start() async {
    failure = null;
    notifyListeners();
    try {
      await api.restore();
      final result = await api.call('session/');
      categories = rows((await api.call('categories/'))['results']);
      _setAccount(result);
      ready = true;
    } catch (error) {
      failure = error.toString();
    }
    notifyListeners();
  }

  void _setAccount(Data account) {
    user = account['user'];
    saved = Set<int>.from(account['saved']);
  }

  Future<Data> request(
    String path, {
    Data? form,
    List<Uint8List> photos = const [],
  }) async {
    try {
      return await api.call(path, form: form, photos: photos);
    } on ApiError catch (err) {
      if (err.status == 401 && user != null) {
        user = null;
        saved.clear();
        refresh();
      }
      rethrow;
    }
  }

  Future<bool> auth(String action, Data data) async {
    final account = await request('users/$action/', form: data);
    if (account['verify'] == true) return false;
    _setAccount(account);
    refresh();
    return true;
  }

  void refresh() {
    revision++;
    notifyListeners();
  }

  Future<void> toggle(int id) async {
    if (saving.isNotEmpty) return;
    saving.add(id);
    final wasSaved = saved.contains(id);
    if (wasSaved) {
      saved.remove(id);
    } else {
      saved.add(id);
    }
    notifyListeners();
    try {
      final result = await request(
        'saved/$id/',
        form: {'item': id, 'save': !wasSaved},
      );
      saved = Set<int>.from(result['saved']);
    } catch (_) {
      if (wasSaved) {
        saved.add(id);
      } else {
        saved.remove(id);
      }
      rethrow;
    } finally {
      saving.remove(id);
      notifyListeners();
    }
  }
}
