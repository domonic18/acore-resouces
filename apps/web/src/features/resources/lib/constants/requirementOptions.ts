export const REQUIRED_SKILL_OPTIONS = [
  { value: 0, label: "0 无要求" },
  { value: 762, label: "762 骑术（Riding）" },
];

// WLK 骑术等级：75/150 地面，225/300 飞行；375 宗师为 CTM 内容
export const RIDING_SKILL_RANK_OPTIONS = [
  { value: 0, label: "0 无要求" },
  { value: 75, label: "75 初级骑术（60% 地面）" },
  { value: 150, label: "150 中级骑术（100% 地面）" },
  { value: 225, label: "225 专家级骑术（150% 飞行）" },
  { value: 300, label: "300 大师级骑术（280%+ 飞行）" },
];

export const CLASS_FLAGS = [
  { value: 1, label: "Warrior 战士" },
  { value: 2, label: "Paladin 圣骑士" },
  { value: 4, label: "Hunter 猎人" },
  { value: 8, label: "Rogue 盗贼" },
  { value: 16, label: "Priest 牧师" },
  { value: 32, label: "Death Knight 死亡骑士" },
  { value: 64, label: "Shaman 萨满" },
  { value: 128, label: "Mage 法师" },
  { value: 256, label: "Warlock 术士" },
  { value: 1024, label: "Druid 德鲁伊" },
];

export const RACE_FLAGS = [
  { value: 1, label: "Human 人类" },
  { value: 2, label: "Orc 兽人" },
  { value: 4, label: "Dwarf 矮人" },
  { value: 8, label: "Night Elf 暗夜精灵" },
  { value: 16, label: "Undead 亡灵" },
  { value: 32, label: "Tauren 牛头人" },
  { value: 64, label: "Gnome 侏儒" },
  { value: 128, label: "Troll 巨魔" },
  { value: 512, label: "Blood Elf 血精灵" },
  { value: 1024, label: "Draenei 德莱尼" },
];
