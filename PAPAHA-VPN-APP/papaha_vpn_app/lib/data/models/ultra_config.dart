/// Конфиг обхода whitelist-bypass (VK / WB Stream / Telemost).
class UltraConfig {
  final int? linkId;
  final String joinLink;
  final String platform;
  final String bypassEngine;

  const UltraConfig({
    this.linkId,
    required this.joinLink,
    this.platform = 'vk',
    this.bypassEngine = 'whitelist',
  });

  factory UltraConfig.fromJson(Map<String, dynamic> json) {
    final link = (json['join_link'] as String?) ??
        (json['vk_link'] as String?) ??
        (json['wb_room'] as String?) ??
        '';
    return UltraConfig(
      linkId: (json['link_id'] as num?)?.toInt(),
      joinLink: link,
      platform: (json['platform'] as String?) ?? 'vk',
      bypassEngine: json['bypass_engine'] as String? ?? 'whitelist',
    );
  }

  bool get isValid => joinLink.isNotEmpty;

  String get platformLabel => switch (platform.toLowerCase()) {
        'wb' || 'wbstream' => 'WB',
        'telemost' || 'tm' => 'TM',
        _ => 'VK',
      };
}
