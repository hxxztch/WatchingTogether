"""Freeze one local experience from a reviewed commit. No scheduler, packager or upload."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from tools.yachiyo_audit import local_source
from tools.yachiyo_feedback import Feedback, encode, offline_path, read_offline, verify, version_key

HOME = ROOT.parent / '八千代体验版'
PYTHON = ROOT.parent / 'watching-together/.venv/Scripts/python.exe'
if not PYTHON.is_file():
    PYTHON = HOME / '.venv/Scripts/python.exe'
FIXED = {
    'app/__init__.py', 'app/ui/__init__.py', 'app/config.py', 'app/room_share.py',
    'app/version.py', 'app/ui/shell.py', 'assets/ai/yachiyo_knowledge.json',
    'assets/ai/yachiyo_baseline.json', 'evaluations/yachiyo/cases.json',
    'tools/yachiyo_experience.py', 'tools/yachiyo_feedback.py',
    'tools/yachiyo_drafts.py', 'tools/yachiyo_draft_editor.py', 'evaluations/yachiyo/dialogue_01.md',
}
# Optional additions. Checkpoints created before these features remain usable.
EXTRA_FILES = {'evaluations/yachiyo/dialogue_02.md', 'tools/yachiyo_comparisons.py',
               'tools/yachiyo_draft_previews.py', 'tools/yachiyo_draft_practice.py'}
LIVE_TOPICS = {
    'X1236': '换个话题挑部片', 'X1237': '交给小八挑', 'X1238': '想看它图什么',
    'X1239': '还没开始看吧', 'X1240': '一起挑部电影', 'X1241': '这次你来选吧',
    'X1242': '为什么选它', 'X1243': '还没开始看电影', 'X1244': '今晚一起选一部',
    'X1245': '已经给了片名', 'X1246': '想看恐怖片', 'X1247': '转述朋友邀请',
    'X1248': '已经开始之后', 'X1249': '已经改挑点心',
    'X1216': '到家还没尽兴', 'X1217': '再绕一圈吗', 'X1218': '早已经躺下',
    'X1219': '现在换你呢', 'X1220': '说的是刚到家时', 'X1221': '你到底绕不绕',
    'X1222': '我最终绕没绕', 'X1223': '走到家门口', 'X1224': '这时问你呢',
    'X1225': '已经躺下还要不要', 'X1226': '真的多走了一圈', 'X1227': '先绕后躺',
    'X1228': '只想了想', 'X1229': '最后没去', 'X1230': '猜的不能当结果',
    'X1231': '绕圈的是她', 'X1232': '他没说想去', 'X1233': '片名里的顺风',
    'X1234': '插了一件新鲜事', 'X1235': '躺下和绕圈无关',
    'X1195': '朋友说想静静', 'X1196': '要不要发消息', 'X1197': '先不说她了',
    'X1198': '换小八问一个问题', 'X1199': '先把问题留着', 'X1200': '引号里的我',
    'X1201': '他想自己待会儿', 'X1202': '朋友希望有人陪', 'X1203': '她想找个人聊聊',
    'X1204': '请我发条消息', 'X1205': '这次明确请他联系', 'X1206': '先不聊他了',
    'X1207': '下次再答', 'X1208': '她说的是我的意愿', 'X1209': '第三个人想静静',
    'X1210': '换成给他发', 'X1211': '她后来改主意了', 'X1212': '是小八猜的愿望',
    'X1213': '转述又换了收信人', 'X1214': '我想自己待一会儿', 'X1215': '还想谈这件事',
    'X1178': '别人问我怎么办', 'X1179': '刚才是谁在问', 'X1180': '她和室友闹别扭',
    'X1181': '原因我也没听明白', 'X1182': '她接下来会怎样', 'X1183': '那你自己会怎样',
    'X1184': '朋友的事还没讲完', 'X1185': '同事刚刚问我', 'X1186': '问我的人是他',
    'X1187': '同学跟家里人吵架', 'X1188': '他会怎么做', 'X1189': '问你自己怎么做',
    'X1190': '问完之后真要我答', 'X1191': '另一位没提到过', 'X1192': '隔了一件事',
    'X1193': '还在确认有没有争执', 'X1194': '片名里的问句',
    'X1156': '比大家早半拍', 'X1157': '你猜怎么着', 'X1158': '后排也跟上了',
    'X1159': '当时真有点慌', 'X1160': '小八也会唱早吗', 'X1161': '你会怎么找回来',
    'X1162': '她说会停，我没停', 'X1163': '合唱又齐了', 'X1164': '是谁带早的',
    'X1165': '还有点得意', 'X1166': '夸一句就好', 'X1167': '先唱的是前排',
    'X1168': '这次唱晚了', 'X1169': '早了多少', 'X1170': '这次我停下来',
    'X1171': '我有没有停下来', 'X1172': '换人不能借拍数', 'X1173': '没说唱晚',
    'X1174': '重来后合上', 'X1175': '朋友在排练', 'X1176': '只是差点抢拍',
    'X1177': '别处慢了半拍',
    'X1139': '刚才谁想看喜剧', 'X1140': '去和室友聊聊', 'X1141': '我们定了看哪种',
    'X1142': '先说自己再说同事', 'X1143': '刚才谁想看动画', 'X1144': '分开两轮才说清楚',
    'X1145': '两个人现在都选了动画', 'X1146': '最后选了第三种', 'X1147': '决定之后问原来',
    'X1148': '再改一次片种', 'X1149': '我的那份', 'X1150': '没有人选过这个',
    'X1151': '换个问题再问', 'X1152': '她的台词里有个我', 'X1153': '两句都是我说的',
    'X1154': '说的同事，问的姐姐', 'X1155': '她突然问要不要',
    'X1120': '今晚轮到我挑片', 'X1121': '两个人没挑到一起', 'X1122': '喜剧和悬疑各一票',
    'X1123': '差点就说随便', 'X1124': '先别教我', 'X1125': '这次问小八挑片',
    'X1126': '要是都说随便', 'X1127': '我想看的还是悬疑', 'X1128': '这回想听主意',
    'X1129': '就当你是我', 'X1130': '换人换片以后', 'X1131': '只要给同事的一句',
    'X1132': '已经说了随便', 'X1133': '差点说过还是没说', 'X1134': '这回真的说出口',
    'X1135': '她差点说', 'X1136': '先讲完再问', 'X1137': '说的是另一位',
    'X1138': '随便用在别的事上',
    'X1104': '明天再改画', 'X1105': '标题少一笔', 'X1106': '哪一笔没讲过',
    'X1107': '揭晓是个点', 'X1108': '点没有画在耳朵上', 'X1109': '就让它听一边',
    'X1110': '回头再问缺哪一笔', 'X1111': '贺卡还差什么', 'X1112': '缺的是一横',
    'X1113': '横和竖', 'X1114': '一横和树', 'X1115': '只有一句是个点',
    'X1116': '猜一笔没说中', 'X1117': '我说的是歌词', 'X1118': '这画已经放下',
    'X1119': '另一个作品',
    'X1085': '我画了张海报', 'X1086': '还没给你看', 'X1087': '你看得见画吗',
    'X1088': '这时才让你猜', 'X1089': '猜错了，是河马', 'X1090': '露出的那只耳朵',
    'X1091': '狐狸与气球', 'X1092': '插画里到底是谁', 'X1093': '做了张明信片',
    'X1094': '贺卡上画的树', 'X1095': '画的内容又改了', 'X1096': '说过不等于看过',
    'X1097': '你能看到我的画吗', 'X1098': '只猜过还没揭晓', 'X1099': '疑问句里的狐狸',
    'X1100': '第二张没有说画什么', 'X1101': '是朋友说的', 'X1102': '纠正后又停下',
    'X1103': '我在说晚霞',
    'X1068': '这回换成小八', 'X1069': '我想听你的做法', 'X1070': '有空不等于约好',
    'X1071': '这回他们约好了', 'X1072': '有空、提议、约好', 'X1073': '换个人再商量',
    'X1074': '要换成你呢', 'X1075': '室友去看书', 'X1076': '直接回那位同事',
    'X1077': '怎么回复室友', 'X1078': '同一件事问我', 'X1079': '这回问的是朋友',
    'X1080': '改问我的做法', 'X1081': '还没打算商量', 'X1082': '没说就定在两点',
    'X1083': '隔了个新话题', 'X1084': '两个人都在说话',
    'X1060': '新方框', 'X1061': '无框眼镜', 'X1062': '没说样式',
    'X1063': '以前见过我吗', 'X1064': '在考虑短发', 'X1065': '戴圆框会好看吗',
    'X1066': '问的是她', 'X1067': '是小八猜的方框',
    'X20': '电影有点无聊', 'X49': '歌名只是猜的', 'X74': '把同人图贴起来', 'X79': '跟同事道谢',
    'X1038': '新眼镜', 'X1039': '新发型', 'X1040': '剪短头发',
    'X1041': '染成蓝色', 'X1042': '适不适合我', 'X1043': '见过我戴眼镜吗',
    'X1044': '没有发照片', 'X1045': '自己喜欢', 'X1046': '不太习惯',
    'X1047': '还记得什么眼镜', 'X1048': '头发染蓝好看吗', 'X1049': '黄色围巾',
    'X1050': '剪刘海', 'X1051': '小猫卫衣', 'X1052': '室友换眼镜',
    'X1053': '正考虑换眼镜', 'X1054': '车票合适吗', 'X1055': '朋友的眼镜',
    'X1056': '隔着数学课', 'X1057': '问的另一件东西', 'X1058': '问小八好看吗',
    'X1059': '她已经说过没见过',
    'X1018': '路口的灯又坏了', 'X1019': '食堂多一勺', 'X1020': '原来是水管',
    'X1021': '窗边那支花', 'X1022': '给同桌的青蛙', 'X1023': '写得有点歪',
    'X1024': '白花开了', 'X1025': '歪掉的笑脸', 'X1026': '车已经开走',
    'X1027': '猫还醒着', 'X1028': '原来是影子', 'X1029': '只有一张车票',
    'X1030': '问彩叶', 'X1031': '下雨你做什么', 'X1032': '问明天的约定',
    'X1033': '同桌约看电影', 'X1034': '难过想哭', 'X1035': '别人问下雪',
    'X1036': '搞砸了一件事', 'X1037': '请帮忙翻译',
    'X1000': '坐着发会儿呆', 'X1001': '不用那么安静', 'X1002': '你随便讲一点',
    'X1003': '观众没走', 'X1004': '你会再唱吗', 'X1005': '等灯亮',
    'X1006': '舍不得散场', 'X1007': '谁说要唱了', 'X1008': '明天见',
    'X1009': '等字幕走完', 'X1010': '晚点见', 'X1011': '一会儿见',
    'X1012': '问唱却查跳舞', 'X1013': '我也想唱', 'X1014': '没问过小八',
    'X1015': '等灯只是问句', 'X1016': '追问台上小八', 'X1017': '谈明天见的意思',
    'X978': '快笑死了', 'X979': '在楼道里喊了一声', 'X980': '隔壁阿姨',
    'X981': '她还应了', 'X982': '那我更尴尬了', 'X983': '又不是很难过',
    'X984': '笑就好了', 'X985': '就这', 'X986': '好好好不笑了',
    'X987': '轮到小八', 'X988': '你也叫错过人吗', 'X989': '不知道就说不知道',
    'X990': '没那么失望', 'X991': '陪我笑一下', 'X992': '就这样啊',
    'X993': '叫错名字', 'X994': '反问有多难过', 'X995': '朋友尴尬',
    'X996': '转述笑就好', 'X997': '换个就这', 'X998': '轮到你猜点数',
    'X999': '听众的经历',
    'X962': '第二个碗', 'X963': '老是问我', 'X964': '又不在答题',
    'X965': '要是你会怎么办', 'X966': '西瓜没分', 'X967': '想留哪个',
    'X968': '玻璃杯当花瓶', 'X969': '盒子放钥匙', 'X970': '总是追问',
    'X971': '不想接受采访', 'X972': '分蛋糕留布丁', 'X973': '没拿两个碗',
    'X974': '真的在考试吗', 'X975': '两样都分了', 'X976': '不是肯定句',
    'X977': '同一种饼干',
    'X946': '今天你先说', 'X947': '这回我先听', 'X948': '再多说两句',
    'X949': '再具体一点', 'X950': '为什么想试', 'X951': '听众也觉得好玩',
    'X952': '第一次搞砸了呢', 'X953': '算了不重画了', 'X954': '杯子敲一敲',
    'X955': '一笔月亮', 'X956': '地图分两色', 'X957': '纸帽失败了',
    'X958': '没说过想试什么', 'X959': '听众换话题', 'X960': '两个主意一起出现',
    'X961': '轮流说字的先后',
    'X936': '把名字再缩短', 'X937': '就叫这个', 'X938': '下句话还要变短吗',
    'X939': '片名也短点', 'X940': '已经一个字', 'X941': '直接选第一个',
    'X942': '还是要求以后短些', 'X943': '有两个名字', 'X944': '换成缩短普通答复',
    'X945': '换人来取名',
    'X919': '一排小橘子', 'X920': '本来以为什么', 'X921': '远远看去',
    'X922': '走到跟前', 'X923': '绕回去再看', 'X924': '想讲给小八听',
    'X925': '橘子能吃吗', 'X926': '给它们起个名字', 'X927': '看着像蛋糕',
    'X928': '树上的苹果', 'X929': '小月亮', 'X930': '买来的橘子',
    'X931': '换过话题', 'X932': '还在猜', 'X933': '真正的橘子',
    'X934': '是别人说的', 'X935': '问另一种东西',
    'X904': '谁写了蜗牛的歌', 'X905': '先写完再问', 'X906': '倒过来问作者',
    'X907': '给风筝写过一首诗', 'X908': '小故事的作者', 'X909': '童谣的作者',
    'X910': '自己的歌词', 'X911': '给云朵的诗', 'X912': '只有想法',
    'X913': '起了名字还没动笔', 'X914': '引用她先给的句子', 'X915': '另有作者',
    'X916': '换一种作品', 'X917': '问片尾的歌', 'X918': '转述朋友的话',
    'X886': '我想写首歌', 'X887': '歌只有一句', 'X888': '把笔留给我',
    'X889': '刚发来的原句', 'X890': '我写得怎么样', 'X891': '喜欢哪几个字',
    'X892': '你说的是真心话吗', 'X893': '不喜欢的地方', 'X894': '不用改了',
    'X895': '换你当主角', 'X896': '我想好了名字', 'X897': '只挑一个字',
    'X898': '风筝的小诗', 'X899': '只写一行', 'X900': '这次请你来写',
    'X901': '换成别人写的', 'X902': '问另一个主角', 'X903': '先问一句话的意思',
    'X876': '雨天选哪样', 'X877': '别问我你选哪个', 'X878': '为什么选听歌',
    'X879': '也可以读书', 'X880': '为什么想读书', 'X881': '刚才说的是听歌',
    'X882': '刚才只是在反问', 'X883': '还有一件新事', 'X884': '没说下雨',
    'X885': '两个都想试',
    'X861': '她会怎么开场', 'X862': '最近的一点兴致', 'X863': '想听她自己的事',
    'X864': '为什么问这个', 'X865': '她现在感兴趣的事', 'X866': '换件好玩的事',
    'X867': '有了点子想找人聊', 'X868': '晚安小八', 'X869': '说晚安就停住',
    'X870': '她以前做过什么', 'X871': '只是引用一句开场', 'X872': '先说另一件事',
    'X873': '点名要听故事', 'X874': '一节课结束了', 'X875': '先听我说再打听',
    'X846': '雨天她想做什么', 'X847': '换她说说雨天', 'X848': '同桌喜欢下雨',
    'X849': '哪种书她想挑', 'X850': '别猜我喜欢哪本', 'X851': '给自己挑一本',
    'X852': '只要刚才的书名', 'X853': '另一次挑了另一本', 'X854': '书架只是假设',
    'X855': '同桌的喜好归谁', 'X856': '常读和想读', 'X857': '刚才提了两本',
    'X858': '书名来自别处', 'X859': '说错了没去过', 'X860': '没有说要读书',
    'X832': '甜甜圈和布丁', 'X833': '为什么选甜甜圈', 'X834': '这次就听你的',
    'X835': '换一组点心', 'X836': '冰淇淋的理由', 'X837': '听小八自己的想法',
    'X838': '确认前问了两次', 'X839': '她挑了布丁', 'X840': '她还没有选',
    'X841': '中间又改过主意', 'X842': '选了别的点心', 'X843': '猜猜我会选哪个',
    'X844': '我已经买好了', 'X845': '同名片子',
    'X816': '放学了', 'X817': '今天有点高兴', 'X818': '根本没有藏宝图',
    'X819': '其实背完了一篇课文', 'X820': '要是你会怎么庆祝', 'X821': '为什么高兴来着',
    'X822': '那张藏宝图呢', 'X823': '抽屉里哪有仙人掌', 'X824': '那道题总算做出来了',
    'X825': '点心和解题哪件在前', 'X826': '没有绕弯的好消息', 'X827': '还没讲真的原因',
    'X828': '没有澄清过地图', 'X829': '真实原因又改口了', 'X830': '只是问有没有做完',
    'X831': '问我的庆祝方式',
    'X802': '小时候讨厌雨天', 'X803': '同桌倒喜欢', 'X804': '后来我也喜欢了',
    'X805': '我小时候也喜欢下雨吗', 'X806': '那现在呢', 'X807': '以前和今天下雨一样吗',
    'X808': '两种感受说在一起', 'X809': '现在还怕打雷吗', 'X810': '不是同一场雨',
    'X811': '只提过同桌', 'X812': '刚才说反了', 'X813': '现在指的是谁',
    'X814': '没有问过小时候', 'X815': '今天还不确定',
    'X788': '不顺路的旧书店', 'X789': '说过那家店长什么样吗', 'X790': '放旧杂志的角落',
    'X791': '以后看不到那个角落', 'X792': '刚才说舍不得什么', 'X793': '这回提过店里的摆设吗',
    'X794': '下雨常去的地方', 'X795': '街角的唱片店', 'X796': '唱片店里有什么',
    'X797': '只提过角落还没说舍不得', 'X798': '提过角落还没专门说它', 'X799': '换了另一家店',
    'X800': '其实说的是朋友', 'X801': '角落里的东西只是个问题',
    'X775': '陪我安静一会儿', 'X776': '还有一次机会', 'X777': '别一下问这么多',
    'X778': '谢谢你听我说这么久', 'X779': '今天陪我说话', 'X780': '今天谢谢小八了',
    'X781': '我得走啦', 'X782': '下次再见', 'X783': '等我吃完再来',
    'X784': '说的只是她走了', 'X785': '连问的例子', 'X786': '再演一次还在问',
    'X787': '道谢后还想听意见',
    'X760': '朋友说她有点难过', 'X761': '两个人在说两件事', 'X762': '拿到想看的演出票',
    'X763': '她没有买到', 'X764': '刚才谁说自己难过', 'X765': '那我是什么心情',
    'X766': '怎么跟她说才好', 'X767': '换过来才是我难过', 'X768': '朋友那边呢',
    'X769': '拿到票的人换了', 'X770': '两个结果不能证明心情', 'X771': '换了一个代词',
    'X772': '两个人都难过', 'X773': '那我呢也能另有所指', 'X774': '朋友买到了',
    'X748': '怕当众说话', 'X749': '没有继续说下去', 'X750': '隔着一声嗯再问',
    'X751': '小八也紧张过吗', 'X752': '登台前跟谁说过', 'X753': '当时最担心的事',
    'X754': '会怯场吗', 'X755': '为什么会紧张', 'X756': '再问跟谁说的',
    'X757': '只说自己的怯场', 'X758': '朋友转述的小八', 'X759': '中间换了人',
    'X736': '没有不开心', 'X737': '也没有觉得轻松', 'X738': '说不清什么心情',
    'X739': '安静待一会儿', 'X740': '这回真的高兴了', 'X741': '别人猜的和自己说的',
    'X742': '刚才说的是失望吗', 'X743': '后来自己又说失望了', 'X744': '别人以为的不算',
    'X745': '否认不能变成确认', 'X746': '说不清哪个字', 'X747': '想一个人待会儿',
    'X723': '心里有点堵', 'X724': '排练好几天却取消了', 'X725': '大家以为我很难过',
    'X726': '真正松了口气的是谁', 'X727': '准备过的辩论赛', 'X728': '同学认为我会失望',
    'X729': '要搬家了', 'X730': '大家都觉得我该高兴', 'X731': '还有一点舍不得',
    'X732': '问演出到底取消没有', 'X733': '帮忙问该怎么办', 'X734': '朋友自己松了口气',
    'X735': '只是想听我把话说完',
    'X710': '一个人去看海了', 'X711': '听海浪很舒服', 'X712': '听雨声也能放松',
    'X713': '在公园走了一趟', 'X714': '回家路上买了热可可', 'X715': '猜可可里加了什么',
    'X716': '换一杯柠檬茶', 'X717': '只是准备出门', 'X718': '不是自己的声音感受',
    'X719': '还没听见风声', 'X720': '是室友买的', 'X721': '现在猜的是汤里加了什么',
    'X722': '两杯还没说是哪杯',
    'X698': '亲手添了一个图案', 'X699': '有点歪的是那颗星星', 'X700': '小八自己选一张纸',
    'X701': '由她自己挑图案', 'X702': '两只船哪里不一样', 'X703': '换成两张书签',
    'X704': '明信片上的兔子', 'X705': '两个图案之间还在犹豫', 'X706': '换了一件手工',
    'X707': '插了一句别的话', 'X708': '她只重复了我的图案', 'X709': '没说画了什么',
    'X689': '还没说热可可里加了什么', 'X690': '换一种方式说还没揭晓', 'X691': '同桌点的也是谜题',
    'X692': '问她有没有公布', 'X693': '已经说出蜂蜜', 'X694': '请她再猜一次',
    'X695': '我猜的是她的口味', 'X696': '还没说自己有没有说错', 'X697': '先说答案后问',
    'X675': '想说一个喜欢的镜头', 'X676': '树叶停下来了', 'X677': '想再多看一会儿',
    'X678': '小八对镜头的感觉', 'X679': '换她来拍结尾', 'X680': '想听她自己的点子',
    'X681': '声音后面那几秒', 'X682': '这会让她想到什么', 'X683': '把那几秒当片头',
    'X684': '这次只想分享', 'X685': '中途已经换了事', 'X686': '那是另一个人说的',
    'X687': '分享以后再问建议', 'X688': '没有请她想结尾',
    'X666': '和室友看了部电影', 'X667': '名字叫没人坐的长椅', 'X668': '这部片你看过吗',
    'X669': '这部电影是室友的作业', 'X670': '片子里没有人', 'X671': '片名里的话不改称呼',
    'X672': '一本书的名字', 'X673': '只是想去看', 'X674': '问的是共同观影',
    'X657': '先不想再说了', 'X658': '换件好玩的事', 'X659': '今天先到这吧',
    'X660': '先不聊电影了', 'X661': '不想再说以后自己换了话题', 'X662': '停的是今天的游戏',
    'X663': '先到这等你', 'X664': '是别人不太想说', 'X665': '好玩的只是片名',
    'X646': '留住这一小段声音', 'X647': '隔着文字能听到吗', 'X648': '这次由我来形容',
    'X649': '纸船还没给她看', 'X650': '她猜得太早了', 'X651': '我刚拍了张照片',
    'X652': '录了几秒，还没说是什么', 'X653': '别把朋友的话听成录音', 'X654': '纸飞机之后聊起车票',
    'X655': '同一句问的是画面', 'X656': '她和那孩子怎么交流',
    'X641': '偶尔换成柠檬茶', 'X642': '饼干只猜中一块', 'X643': '今天平时选的是同一杯',
    'X644': '朋友的咖啡', 'X645': '今天改喝牛奶',
    'X632': '能早一点回家了', 'X633': '今晚轮到小八来问', 'X634': '你现在想喝哪杯',
    'X635': '是问你刚挑的那杯', 'X636': '换我自己挑饮料', 'X637': '今天想换个口味',
    'X638': '朋友喜欢喝什么', 'X639': '问句不是她下的单', 'X640': '第二问已经另起话题',
    'X622': '给明天留块点心', 'X623': '揭晓两个口味', 'X624': '那你更想挑哪块',
    'X625': '我是问你会挑哪种松饼', 'X626': '提前吃了一块', 'X627': '隔了几件事还剩哪块',
    'X628': '换两种蛋糕再问', 'X629': '还没公布答案', 'X630': '又买了一份',
    'X631': '其实没有吃掉',
    'X612': '明天想和同桌去看展', 'X613': '对方临时有事', 'X614': '票已经买好了',
    'X615': '三点以后她又能来了', 'X616': '这次换成你会怎么办', 'X617': '见面时间定下来了',
    'X618': '去的人是我同桌', 'X619': '和朋友看电影', 'X620': '另外一个人来消息',
    'X621': '没空和有空',
    'X602': '今天就说到这里', 'X603': '不用再从头讲', 'X604': '说点轻松的',
    'X605': '换件开心的事', 'X606': '先收拾一下书包', 'X607': '我回来啦',
    'X608': '今天聊到这里晚安', 'X609': '等一下再回来听', 'X610': '回来是歌名',
    'X611': '说的是在哪里等',
    'X590': '我也写了一首同名歌', 'X591': '我没给你听过呀', 'X592': '那你知道我写了什么吗',
    'X593': '歌里写的是我们去海边', 'X594': '换你给这首歌起名', 'X595': '两个歌名挑一个',
    'X596': '我是问你自己喜欢哪个', 'X597': '两个名字是给什么起的', 'X598': '告诉你主题后再问',
    'X599': '同学也写了一首歌', 'X600': '两个片名都想看', 'X601': '选到备选以外去了',
    'X578': '海边来了一位小朋友', 'X579': '当时能聊天吗', 'X580': '谁说不出话',
    'X581': '小时候的外号', 'X582': '反过来是谁取的', 'X583': '我总把两个名字搞混',
    'X584': '听见她唱歌之后', 'X585': '接着讲那首歌', 'X586': '再后来见到她了吗',
    'X587': '刚才还提到另一首歌', 'X588': '我写的海边那个孩子', 'X589': '换了人再问谁说不出话',
    'X569': '看展约了谁', 'X570': '已经定下来的时间', 'X571': '歌里的海边',
    'X572': '改到五点半', 'X573': '两个不同的约', 'X574': '还没约好',
    'X575': '已经取消', 'X576': '这次她指谁', 'X577': '说的是哪家展馆',
    'X561': '听清了，接着讲', 'X562': '听清了再说好', 'X563': '主意是哪件事的',
    'X564': '再往下讲一点', 'X565': '改成陪一会儿', 'X566': '问清后婉拒',
    'X567': '听错了一个主语', 'X568': '她已经重问过一次了',
    'X554': '这次点的那杯', 'X555': '平时那一杯', 'X556': '今天换口味',
    'X557': '又换回了拉面', 'X558': '只说了想换', 'X559': '同桌点的',
    'X560': '还在请她猜',
    'X31': '说好了你来选', 'X32': '刚才说你挑我放', 'X33': '门打开之前', 'X35': '帮我推荐一部电影',
    'X547': '书落在图书馆', 'X548': '排练的节目被撤了', 'X549': '这次迟到的人是我',
    'X550': '已经发过消息了', 'X551': '改成室友来不及', 'X552': '临时换了一件事',
    'X553': '问过负责人了',
    'X541': '到了地球以后', 'X542': '从那首出道曲往后', 'X543': '去倒杯水再回来',
    'X544': '说完虾想起的鱼', 'X545': '中间已经聊起猫了', 'X546': '朋友讲的同名歌',
    'X534': '谁叫谁老爷爷', 'X535': '海边那孩子说的话', 'X536': '酒吧认识的朋友',
    'X537': '谁等不及了', 'X538': '彩叶给她的名字', 'X539': '听众在酒吧交的朋友',
    'X540': '那段没唱的日子',
    'X528': '明明是我来问你', 'X529': '小八，问你呢', 'X530': '想听你的口味',
    'X531': '刚才她已经选过了', 'X532': '这次是替我挑', 'X533': '问你呢是句台词',
    'X523': '话说到海边了', 'X524': '答应了又歇了一下', 'X525': '当然想听啦',
    'X526': '只答应陪我', 'X527': '想听的是我写的歌',
    'X514': '红茶后面没打逗号', 'X515': '小八喜欢哪一口', 'X516': '歌名和回问挨在一起',
    'X517': '我还没选好', 'X518': '今天先保密', 'X519': '隔了一句再问她',
    'X520': '问句就是歌名', 'X521': '刚问了另外一个问题', 'X522': '把她说过的话转给我听',
    'X504': '没让你想办法', 'X505': '先等我说完', 'X506': '现在一起想办法',
    'X507': '如果是小八呢', 'X508': '先别问怎么办', 'X509': '不安慰，给个主意',
    'X510': '还拿不定主意', 'X511': '同桌问的办法', 'X512': '话没说完她就走了',
    'X513': '要是换作她',
    'X495': '想听后来的事', 'X496': '一个问号的差别', 'X497': '捕鱼的下文',
    'X498': '听到这儿就好', 'X499': '等我开口', 'X500': '一起坐一会儿',
    'X501': '愿意听个办法', 'X502': '要做选择的一问', 'X503': '她问过的事',
    'X487': '饭团里要加芥末吗', 'X488': '我是真的敢吃', 'X489': '篮子刚系上丝带', 'X490': '我刚刚逗你的',
    'X491': '真的喜欢加班吗', 'X492': '歌里唱的那句', 'X493': '杯底的小兔子', 'X494': '再坐一首歌',
    'X481': '原来小八当真了', 'X482': '小八也在逗你', 'X483': '咖啡是首歌',
    'X484': '酸的也能开玩笑', 'X485': '这回真喜欢加班', 'X486': '是谁在说反话',
    'X469': '坏心情都没了', 'X470': '心里更委屈了', 'X471': '她把结局藏好了',
    'X472': '她刚说漏嘴了', 'X473': '天才把旋律删了', 'X474': '差点迟到',
    'X475': '听完才问你信吗', 'X476': '前半句说喜欢松饼', 'X477': '这句又收回去了',
    'X478': '这首歌叫你信吗', 'X479': '芥末是真的喜欢', 'X480': '就一句谢谢',
    'X435': '听小八喊一声', 'X436': '就这一次好不好', 'X437': '只要一声', 'X438': '那什么时候才行',
    'X439': '话是替同桌问的', 'X440': '喊的是谁', 'X441': '怎样才愿意', 'X442': '想让我做点什么',
    'X443': '怎么样才能听到', 'X444': '换成练习吉他', 'X445': '聊到社团面试了', 'X446': '轮到她决定',
    'X423': '跟着她哼了两声', 'X424': '是等我接唱吗', 'X425': '我在这里接一句', 'X426': '她当时知道吗',
    'X427': '哼起来总差半拍', 'X428': '唱歌的是隔壁', 'X429': '彩叶也喜欢这里呢', 'X430': '变过的那一段',
    'X431': '后来是你添进去的', 'X432': '想知道她真选了哪句', 'X433': '这是听众自己的改编', 'X434': '她说的是地图',
    'X411': '当年发过一条弹幕', 'X412': '认得出是哪一条吗', 'X413': '现在能喊一声吗', 'X414': '明晚我也会来',
    'X415': '发弹幕的是朋友', 'X416': '中途换了件事', 'X417': '只是想听一次', 'X418': '今天试试另一个名字',
    'X419': '当时用的是哪个网名', 'X420': '现在的称呼', 'X421': '也有不能破例的称呼', 'X422': '念一遍比分',
    'X399': '小八能赢我吗', 'X400': '赢了还比不比', 'X401': '我给她投一票', 'X402': '我赢了然后呢',
    'X403': '收工就不比了', 'X404': '战书写在台词里', 'X405': '半秒钟的工夫', 'X406': '展览开在哪儿',
    'X407': '收到一份特别的奖', 'X408': '书签藏了个机关', 'X409': '现在轮到你问我', 'X410': '说起上台前',
    'X387': '路过来打个招呼', 'X388': '早上叫她一声', 'X389': '轻轻敲个门', 'X390': '换一种招呼',
    'X391': '歌名也叫你好', 'X392': '打完招呼还有下半句', 'X393': '累得只想喊她', 'X394': '还得值一会儿班',
    'X395': '收工前那一点盼头', 'X396': '一句话说完的难处', 'X397': '已经收工啦', 'X398': '朋友还在忙',
    'X371': '今晚想听你唱歌', 'X372': '就想听那一首', 'X373': '睡前点一首', 'X374': '又怕你累着',
    'X375': '八千代会唱歌吗', 'X376': '这里能发语音吗', 'X377': '我只是在夸你', 'X378': '唱歌那天的事',
    'X379': '这次换我唱', 'X380': '她问完我选了', 'X381': '你帮我挑一首', 'X382': '没听到歌声',
    'X383': '下次再唱也行', 'X384': '朋友那首同名歌', 'X385': '刚才是在挑电影', 'X386': '我没听见门铃',
    'X359': '我今天真的好累', 'X360': '隔了好几天', 'X361': '喊完名字慢慢说', 'X362': '我是转述给你听',
    'X363': '两种喊法', 'X364': '这是我刚写的台词', 'X365': '这次是我问你的', 'X366': '我先承认了',
    'X367': '歇一会儿以后', 'X368': '她刚才选过了', 'X369': '刚刚已经说了呀', 'X370': '一上来只问那你呢',
    'X343': '我们刚刚讲到哪儿', 'X344': '松饼讲到一半', 'X345': '外号的下半段', 'X346': '这次我听着',
    'X347': '我还想听一点', 'X348': '想听一件旧事', 'X349': '先讲到这里', 'X350': '隔了两次暂停',
    'X351': '还没开始讲', 'X352': '轮到我说自己的歌', 'X353': '话题换成了小猫', 'X354': '我家也唱这首',
    'X355': '是你先提的歌', 'X356': '这是同一首歌吗', 'X357': '站在摩天轮上的猫', 'X358': '我想问的是片名',
    'X327': '让我静一静', 'X328': '别走，陪我一下', 'X329': '你说，我听', 'X330': '让我缓一会儿',
    'X331': '我想一个人待会儿', 'X332': '能陪我坐会儿吗', 'X333': '给我说点什么吧', 'X334': '静静是歌名',
    'X335': '我问她能不能陪我', 'X336': '讲到这儿吧', 'X337': '不用继续了', 'X338': '想听月读的事',
    'X339': '小猫先说到这里', 'X340': '讲完陪我一会儿', 'X341': '是我对他说的', 'X342': '说到这里我想起来了',
    'X317': '我也可以收下吗', 'X318': '当年写给我的吗', 'X319': '也想收到你的歌', 'X320': '想把歌当礼物',
    'X321': '我写了一首同名歌', 'X322': '猜猜我的歌送谁', 'X323': '妈妈总唱的那首', 'X324': '没说要送什么',
    'X325': '现在能唱给我听吗', 'X326': '听歌想起我妈',
    'X305': '这首歌送给谁', 'X306': '是她一个人写的吗', 'X307': '那一次是谁在唱', 'X308': '后来谁改了歌',
    'X309': '她先听还是先写', 'X310': '还没见过辉夜', 'X311': '从哪首歌认识你', 'X312': '原作明说过吗',
    'X313': '怎么听见未来的歌', 'X314': '朋友也唱过这一首', 'X315': '换了一首六月雨', 'X316': '问现实署名',
    'X297': '海风还是微风', 'X298': '他选了另一个', 'X299': '我的名字呢', 'X300': '还记得叫我什么吗',
    'X301': '不能随便喊的那个', 'X302': '谁去叫外卖', 'X303': '给猫挑个名字', 'X304': '原来是网名',
    'X285': '两个名字选哪一个', 'X286': '那就这么喊你', 'X287': '远处有人喊旧名', 'X288': '我喊一声试试',
    'X289': '被发现了', 'X290': '这就算答应吗', 'X291': '说过不愿意', 'X292': '刚才为什么这么选',
    'X293': '能再喊一回吗', 'X294': '只问谁先出场', 'X295': '隔了个话题', 'X296': '给别人起名',
    'X275': '谁给我报了名', 'X276': '陪我生会儿气', 'X277': '就是气他们没问', 'X278': '不用替我生气啦',
    'X279': '这次来商量办法', 'X280': '还没说缘由', 'X281': '我还挺高兴的', 'X282': '没有人替我报名',
    'X283': '别跟着我生气', 'X284': '这个指什么',
    'X261': '大家想让我留下', 'X262': '又怕他们失望', 'X263': '要留在合唱团吗', 'X264': '小八还想聊吗',
    'X265': '那就为了你留下', 'X266': '你也会失望吗', 'X267': '决定留下', 'X268': '决定去试试', 'X269': '这回想走的是谁',
    'X270': '下一句才说自己的打算', 'X271': '留下签名', 'X272': '我也是这样想的', 'X273': '说的是留下来陪你', 'X274': '留下录音',
    'X239': '这几天有没有惦记我', 'X240': '我先说了', 'X241': '那你呢', 'X242': '你真的会想我吗',
    'X243': '别再逗我', 'X244': '有亿点点想你', 'X245': '只有一点点吗', 'X246': '小八已经说过了',
    'X247': '先说想你', 'X248': '刚说完晚安', 'X249': '回来补一句明天见', 'X250': '刚才忘了道晚安',
    'X251': '说到晚饭了', 'X252': '没有上文的追问', 'X253': '我想你误会了', 'X254': '你想我怎么做',
    'X255': '他承认了吗', 'X256': '有亿点点累', 'X257': '我在取歌名', 'X258': '今天的第一句', 'X259': '洗衣机里的衣服',
    'X260': '称呼还是由她决定',
    'X223': '说好了明晚见', 'X224': '松了口气呀', 'X225': '抱歉我老是改时间', 'X226': '能改到明晚吗',
    'X227': '改到哪天合适', 'X229': '到底换到了哪一天', 'X230': '明早一起听歌', 'X231': '以为我要爽约啦',
    'X232': '我是不是很麻烦', 'X233': '考试过了', 'X234': '是我和同学', 'X235': '我说的是她',
    'X217': '今晚看什么来着', 'X218': '她答应改期了吗', 'X219': '新窗口的同一个问题', 'X220': '今晚陪我看场电影',
    'X221': '先别翻之前的聊天', 'X222': '说好的是小林和我',
    'X191': '从一张松饼到整个月读', 'X192': '谁发现脚下的秘密', 'X193': '一桶枫糖够吗', 'X194': '划一艘黄油小船',
    'X195': '真的统计过吗', 'X196': '公式书也这样说吗', 'X197': '那时你吃得到吗', 'X198': '只问地图的样子',
    'X199': '小八喜欢松饼吗', 'X200': '回到厨房', 'X201': '给松饼店取个名', 'X202': '两只不同色的袜子',
    'X203': '为什么要建月读', 'X204': '你能吃辣吗',
    'X205': '这一块蛋糕给你吧', 'X206': '我饱了你吃吧', 'X207': '其实我也馋', 'X208': '留给明早回家的妹妹',
    'X209': '做早餐时听见的歌', 'X210': '录歌时也能吃吗',
    'X185': '剪完了却不满意', 'X186': '只有两种颜色的动画', 'X187': '录歌时和朋友吵了架',
    'X188': '停电之前没保存', 'X189': '换个手机铃声', 'X190': '歌名做成壁纸',
    'X170': '唱着唱着想起你', 'X171': '八音盒要转好久', 'X172': '一跳就打结的华尔兹', 'X173': '同桌唱到一半笑了',
    'X174': '同桌是故意的吗', 'X175': '那你录原版的时候呢', 'X176': '你当时也紧张吗',
    'X177': '我翻唱过，歌写给谁', 'X178': '想核对现实署名', 'X180': '猜猜我为什么唱', 'X181': '喜欢我的声音吗',
    'X182': '录了一场演出',
    'X156': '刚写完第一支曲子', 'X157': '我会的五个音', 'X158': '舍不得换了', 'X159': '第一部动画',
    'X160': '只用了两种颜色', 'X161': '这两种颜色真争气', 'X162': '说着说着饿了', 'X163': '想留下的是手机',
    'X164': '同学做的动画', 'X165': '这次想听建议', 'X166': '写的是听后感', 'X167': '好听吗',
    'X168': '你又没听过', 'X169': '雨声好听吗', 'X183': '你要听吗',
    'X148': '多出来的那张票', 'X149': '终于开口来约她', 'X150': '末班车赶得上吗', 'X151': '再看一集呢',
    'X152': '这个位置是给姐姐的', 'X153': '我改主意啦', 'X154': '小八自己想看吗', 'X155': '退票要扣钱',
    'X130': '第 50 轮 · 还记得约定吗', 'X131': '那天你答应了吗', 'X132': '最多看几集',
    'X133': '临时取消了', 'X134': '那时间呢', 'X135': '周六一起看电影', 'X136': '同桌约我看什么', 'X137': '我们看完了吗',
    'X140': '想约你一起听歌', 'X141': '这首歌写给谁', 'X142': '现实里的署名', 'X143': '这次你挑',
    'X144': '周日她有空吗', 'X147': '先说好只看一集',
    'X112': '你更喜欢哪一个名字', 'X113': '再轻轻喊一次', 'X114': '忽然这么听话', 'X115': '我该怎么叫你',
    'X120': '咬一口月读', 'X121': '给月读抹上草莓酱', 'X122': '最初那几个音',
    'X123': '只会画圆圈', 'X126': '最后那一点尾音', 'X128': '那一声换气',
    'X104': '分身也想放假', 'X105': '刚才为什么不说话', 'X106': '输了会不甘心吗',
    'X107': '松饼让你想起谁', 'X108': '她会听见吗', 'X109': '说一句怯场的事',
    'X110': '跟我说晚安', 'X111': '今天不聊了',
    'X82': '初次见面，你是谁呀', 'X83': '在逃甜筒', 'X84': '不喜欢这个简称',
    'X85': '亲昵的称呼', 'X86': '再问一次行不行', 'X87': '那我该怎么做',
    'X88': '别再问了', 'X89': '可以继续聊吗', 'X91': '算了，你忙你的',
    'X92': '一句反话', 'X93': '尊嘟假嘟', 'X94': '鸭梨山大', 'X95': '被尾音硬控',
    'X96': '拆周边', 'X97': '给小鸟喂谷子', 'X101': '谐音名字',
}
TOPICS = {
    **LIVE_TOPICS,
    'X61': '评论原来是广告', 'X64': '有人给我画了同人图', 'X63': '收到留言的是同事',
    'X65': '片尾的猫', 'X60': '留言不见了', 'X62': '空空的评论区',
    'X72': '群里来了消息', 'X75': '另一个群', 'X76': '只有她收到', 'X77': '妹妹先看完了', 'X78': '投稿之后',
    'X47': '最后那声换气', 'X46': '彩叶什么时候写的歌', 'X55': '追问具体日期', 'X56': '副歌里的一声笑',
    'X57': '尾音录了几遍', 'X41': '室友的闹钟', 'X29': '到底看哪部电影', 'X43': '煮泡面时听的歌',
    'Y07': '我又不是彩叶', 'X04': '想听你讲这首歌', 'X28': '她爱吃的松饼', 'X30': '雨天最喜欢什么',
    'X39': '朋友还想睡回去', 'X40': '不敢给室友打电话', 'X42': '把歌剪成了上课铃',
    'X44': '放下闹钟的话题', 'X45': '这首歌是谁写的', 'X54': '听腻了再问来历',
    'X68': '同事说想吐槽', 'X70': '买了一本书', 'Y09': '喜欢最后的换气',
}
LAUNCH = r'''@echo off
setlocal
chcp 65001 >nul
set "BIN=%~dp0..\..\watching-together\.venv\Scripts"
if not exist "%BIN%\python.exe" set "BIN=%~dp0..\.venv\Scripts"
if /I "%~1"=="--check" goto check
if not exist "%BIN%\pythonw.exe" goto missing
start "" "%BIN%\pythonw.exe" -I -B -X utf8 "%~dp0tools\yachiyo_experience.py"
exit /b %errorlevel%
:missing
echo 未找到本机主程序的 Python 环境。
pause
exit /b 1
:check
"%BIN%\python.exe" -I -B -X utf8 "%~dp0tools\yachiyo_experience.py" --check
exit /b %errorlevel%
'''
# Keep the original launcher valid for already staged versions.
_ORIGINAL_LAUNCH = LAUNCH.replace(r'if not exist "%BIN%\python.exe" set "BIN=%~dp0..\.venv\Scripts"' + '\n', '')
POINTER = '@echo off\r\nchcp 65001 >nul\r\ncall "%~dp0{}\\打开八千代.cmd"\r\n'


def git(*args, data=None):
    return subprocess.run(['git', '--no-optional-locks', '-c', 'core.quotepath=false', *args],
                          input=data, cwd=ROOT, capture_output=True, check=True).stdout


def included(path):
    return (path in FIXED or path in EXTRA_FILES or bool(re.fullmatch(r'app/(?:ui/)?(?:ai|yachiyo)_[a-z0-9_]+\.py', path))) \
        and not local_source(path)


def files_from(commit):
    names = git('ls-tree', '-r', '--name-only', '-z', commit).decode('utf-8').split('\0')
    selected = sorted(p for p in names if included(p))
    if not FIXED.issubset(selected):
        raise ValueError('当前提交缺少体验版源文件。')
    if git('diff', '--name-only', commit, '--', *selected):
        raise ValueError('体验版源文件尚有未提交的变动，请先核对。')
    stream = git('cat-file', '--batch', data=''.join(commit + ':' + p + '\n' for p in selected).encode())
    result, offset = {}, 0
    for name in selected:
        end = stream.index(b'\n', offset)
        _, kind, size = stream[offset:end].split()
        offset = end + 1
        if kind != b'blob':
            raise ValueError('体验版只接受普通文件。')
        result[name] = stream[offset:offset+int(size)]
        offset += int(size) + 1
    if offset != len(stream):
        raise ValueError('提交内容读取不完整。')
    return result


def samples(inputs, deck, topics):
    from app.ai_archive_replies import read_archive
    from app.ai_author import AuthorLibrary
    from app.ai_baseline import author_workspace
    if not author_workspace():
        return {}
    reading = read_archive(AuthorLibrary(), studies=True)
    return matching_samples(reading.replies, inputs, deck, topics)


def matching_samples(replies, inputs, deck, topics):
    """Pair by experiment, source record, question, setup, draw and current public input."""
    found, grouped = {}, defaultdict(dict)
    for item in replies:
        side = item.study
        if not side or side.case not in topics or side.series not in (
                'P1-002C', 'P1-003', 'P1-003C', 'P2-004', 'P2-004B'):
            continue
        source = deck[side.case]
        if (item.sample.question != source['ask'] or item.context != tuple(map(tuple, source.get('prior', ())))):
            continue
        group = grouped[side.series, side.case, side.repeat, item.reference[:-1]]
        if side.side in group:
            raise ValueError('同一题出现重复的试读。')
        group[side.side] = item
    for (_, key, repeat, _), pair in grouped.items():
        if (pair.keys() == {'A', 'B'} and pair['B'].study.assembled == inputs[key]
                and pair['A'].study.assembled != inputs[key]):
            pair['A'].sample.validate()
            pair['B'].sample.validate()
            answers = found.setdefault(key, {})
            if repeat in answers:
                raise ValueError('同一题出现多份试读，请先核对。')
            answers[repeat] = pair
    if not found:
        return {}

    def collect(side):
        return {key: [answers[i][side].sample.answer for i in sorted(answers)] for key, answers in found.items()}

    return dict(format=2, answers=collect('B'), others=collect('A'))


def put(directory, files, meta):
    """Write to a brand new staging directory. Never repair or overwrite an older edition."""
    target = directory / meta['slot']
    target.mkdir()
    files = dict(files)
    for name, command in (('打开八千代.cmd', LAUNCH), ('我来改对白.cmd', LAUNCH.replace(
            'yachiyo_experience.py"', 'yachiyo_experience.py" --drafts'))):
        files[name] = command.replace('\n', '\r\n').encode('utf-8')
    for name, data in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    meta = dict(meta, files={p: sha256(raw).hexdigest() for p, raw in files.items()})
    (target / 'version.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    verify(target)
    return target


def check(target):
    verify(target)
    result = subprocess.run([str(PYTHON), '-I', '-B', '-X', 'utf8', str(target / 'tools/yachiyo_experience.py'),
                             '--check'], check=True, capture_output=True, timeout=40)
    if not result.stdout.startswith(b'OK '):
        raise ValueError('离线试启动失败。')
    return result.stdout.decode('utf-8').strip()


def current_slot():
    pointer = HOME / '打开最新版.cmd'
    if pointer.is_symlink() or pointer.resolve() != pointer:
        raise ValueError('请先核对最新版入口的实际位置。')
    if not pointer.exists():
        return ''
    match = re.fullmatch(re.escape(POINTER).replace(r'\{\}', r'(\d{8}-\d{4})'),
                         pointer.read_bytes().decode('utf-8'))
    if not match:
        raise ValueError('已有同名入口，请先检查。')
    version_key(match[1], '0' * 40)
    return match[1]


def activate(slot, digest):
    """Select the checked snapshot, even if development has since moved on."""
    version_key(slot, '0' * 40)
    target = HOME / slot
    manifest = target / 'version.json'
    if target.resolve() != target or manifest.resolve() != manifest:
        raise ValueError('请先核对固定版目录。')
    if sha256(manifest.read_bytes()).hexdigest() != digest:
        raise ValueError('固定版清单与准备时不一致。')
    meta = verify(target)
    launcher = target / '打开八千代.cmd'
    if (meta['slot'] != slot or launcher.name not in meta['files'] or launcher.resolve() != launcher
            or launcher.read_bytes() not in {script.replace('\n', '\r\n').encode('utf-8')
                                             for script in (LAUNCH, _ORIGINAL_LAUNCH)}):
        raise ValueError('固定版编号或启动文件不匹配。')
    current = current_slot()
    if current > slot:
        raise ValueError('已有更新的入口。旧版请从对应的日期目录打开。')
    if current != slot:
        with TemporaryDirectory(dir=HOME, prefix='.shortcut-') as d:
            pending = Path(d) / '打开最新版.cmd'
            pending.write_bytes(POINTER.format(slot).encode('utf-8'))
            if current_slot() != current:
                raise ValueError('准备期间最新版入口已变化。')
            pending.replace(HOME / pending.name)


def create(slot, focus, topics, with_samples, *, stage_only=False):
    from tools.yachiyo_prompt_lab import replay
    from app.ai_release import validate_release_data
    commit = git('rev-parse', 'HEAD').decode().strip()
    version_key(slot, commit)
    if not focus.strip() or len(focus) > 95:
        raise ValueError('请用一句话说明这次想体验的变化。')
    if not PYTHON.is_file() or not PYTHON.with_name('pythonw.exe').is_file():
        raise ValueError('本机运行环境不完整。')
    target = HOME / slot
    if target.exists():
        raise FileExistsError('固定版已存在。')
    if not stage_only:
        current_slot()
    files = files_from(commit)
    validate_release_data(ROOT)
    report = replay()
    if any(c['errors'] for c in report['cases']):
        raise ValueError('公开试题未通过。')
    deck = {it['id']: it for it in json.loads(files['evaluations/yachiyo/cases.json'])}
    inputs = {c['id']: c['assembled'] for c in report['cases']}
    for key in topics:
        if key not in inputs or key not in deck:
            raise ValueError('题目不存在。')
    # Live-only questions have no archived pair yet. Never borrow a different prompt's answers.
    studies = {key: name for key, name in topics.items() if key not in LIVE_TOPICS}
    payload = samples(inputs, deck, studies) if with_samples and studies else {}
    if with_samples and set(payload.get('answers', {})) != set(studies):
        raise ValueError('有话题没有与本版输入匹配的离线对照，先检查题目或明确只提供试聊。')
    meta = dict(slot=slot, commit=commit, focus=focus, topics=list(topics.items()),
                inputs={code: inputs[code] for code in topics},
                public_cases=len(inputs), requests=sum(c['requests'] for c in report['cases']))
    HOME.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=HOME, prefix='.preparing-') as stage:
        if payload:
            data = encode(payload)
            meta['offline_hash'] = sha256(data).hexdigest()
            deck_path = offline_path(slot, commit)
            deck_path.parent.mkdir(exist_ok=True, parents=True)
            if deck_path.exists():
                from tools.yachiyo_feedback import decode
                stored = deck_path.read_bytes()
                if decode(stored) != payload:
                    raise ValueError('同版已有不同的试读资料。')
                meta['offline_hash'] = sha256(stored).hexdigest()
            else:
                with deck_path.open('xb') as out:
                    out.write(data)
        prepared = put(Path(stage), files, meta)
        check(prepared)
        if target.exists() or git('rev-parse', 'HEAD').decode().strip() != commit:
            raise ValueError('准备期间版本发生变化。')
        prepared.rename(target)
    print(check(target))
    latest = max([slot] + [p.name for p in HOME.iterdir()
                           if re.fullmatch(r'\d{8}-\d{4}', p.name) and (p / 'version.json').is_file()])
    digest = sha256((target / 'version.json').read_bytes()).hexdigest()
    if stage_only:
        print('已准备，最新版入口未变。确认切换时使用', 'activate', slot, digest)
    elif latest == slot:
        activate(slot, digest)
    print(target / '打开八千代.cmd')
    return digest


def _edition(slot, commit):
    """Read the fixed edition without importing or running code from it."""
    version_key(slot, commit)
    root = HOME / slot
    meta = verify(root)
    if meta['slot'] != slot or meta['commit'] != commit:
        raise ValueError('版本不符。')
    deck = json.loads((root / 'evaluations/yachiyo/cases.json').read_text(encoding='utf-8'))
    topics = dict(meta['topics'])
    return meta, {c['id']: c for c in deck if c['id'] in topics}


def review_report(report, reviews, skipped=0):
    """Use deliberate misses to suggest public replays. Never emit private text or turn it into grades."""
    from app.ai_prompt_suite import GROUPS, read_suite
    from app.ai_review_patterns import review_features
    cases, lessons = read_suite()
    current = {c['id']: c['assembled'] for c in report['cases']}
    by_case = defaultdict(set)
    for code, lesson in lessons.items():
        for group in GROUPS:
            for item in lesson[group]:
                if item in current:
                    by_case[item].add(code)
    included_lessons = set().union(*by_case.values())
    batches = defaultdict(list)
    for item in reviews:
        batches[item.slot, item.commit, item.origin, item.sample.provider].append(item)
    results = []
    for (slot, commit, origin, provider), batch in sorted(batches.items()):
        try:
            meta, deck = _edition(slot, commit)
            offline = read_offline(meta) if origin == 'offline' else {}
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            meta, deck, offline = {}, {}, {}
        totals, follow, related, manual = Counter(), defaultdict(set), defaultdict(set), Counter()
        free = [row.sample for row in batch if not row.case and row.sample.kind == 'miss']
        clues = review_features(free)
        for item in batch:
            key, sample = item.case, item.sample
            if not key:
                totals['自由试聊', sample.kind] += 1
                if sample.kind == 'miss':
                    manual[sample.focus] += 1
                    for code, lesson in lessons.items():
                        if code not in included_lessons:
                            continue
                        matches = set(lesson.get('clues', ())) & set(clues.get(sample.uid, ()))
                        if matches:
                            related[code].update(matches)
                continue
            if key not in current and key in cases:
                continue
            source = deck.get(key)
            if not source or sample.question != source.get('ask') or (
                    origin == 'offline' and sample.answer not in offline.get(key, ())):
                totals['题面或来源待核对', sample.kind] += 1
                continue
            if key not in current or any(source.get(k) != cases[key].get(k) for k in ('ask', 'prior')):
                totals['旧题面', sample.kind] += 1
                continue
            signature = meta.get('inputs', {}).get(key)
            status = ('未记录输入' if not signature else
                      '与当前输入相同' if signature == current[key] else '历史输入')
            totals[status, sample.kind] += 1
            if sample.kind == 'miss':
                for code in by_case[key]:
                    follow[code, status].add(key)
        if totals:
            results.append(dict(slot=slot, revision=commit[:7], origin=origin, provider=provider,
                                counts=dict(totals), manual=dict(manual),
                                related={key: sorted(v) for key, v in related.items()},
                                revisit={key: sorted(v) for key, v in follow.items()}))
    return dict(skipped=skipped, batches=results)


def comparison_summary():
    from app.ai_prompt_suite import GROUPS, read_suite
    from tools.yachiyo_comparisons import Comparisons, RESULTS

    if not Comparisons.path().is_file():
        return
    try:
        study = Comparisons()
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        print('同题盲选暂时无法读取，不计入本版评价。')
        return
    print('历史实验', study.series, '只统计本机主动选择，与固定版分开。')
    for (model, mode, label), n in sorted(study.counts().items()):
        print(' ', model, mode, RESULTS[label], n)
    cases, lessons = read_suite()
    for item, vote in zip(study.items, study.votes):
        if not vote.choice:
            continue
        current = cases.get(item.case, {})
        related = [k for k, lesson in lessons.items() if any(item.case in lesson[role] for role in GROUPS)]
        if current.get('ask') != item.question or current.get('prior', []) != item.history:
            related = ['旧题面']
        elif vote.choice == 'skip':
            related = ['单独换题']
        print(' ', item.case, item.model, RESULTS[item.source(vote.choice)], '盲选' if vote.blind else '看过来源',
              '有评语' if vote.note else '', '、'.join(related))


def practice_notes(book, cases, lessons):
    """Only recommend a full, reviewed scene. Never infer an opinion from an unanswered turn."""
    from tools.yachiyo_draft_practice import practice_pair

    for scene in book.scenes:
        codes = [turn.code for turn in scene.turns]
        states = {book.status(c) for c in codes}
        if 'edited' not in states or not states <= {'kept', 'edited'}:
            continue
        pair = practice_pair(book.key, codes[0], cases)
        if not pair:
            continue
        lesson, left, right = pair
        entry = lessons.get(lesson)
        if entry and {left, right} <= set(entry['replay'] + entry['variants'] + entry['controls']):
            yield f'复查 {codes[0]} 至 {codes[-1]} 轮  {lesson}  {left} / {right}'


def draft_notes(book):
    """Review only saved choices. Keep the author's words out of the report."""
    from tools.yachiyo_drafts import message_changes, review_gap, review_runs

    for status, label in (('edited', '改写轮次'), ('removed', '删答轮次'), ('unsuitable', '问题不合适')):
        codes = sorted(code for code in book.reviewed if book.status(code) == status)
        if codes:
            yield label + ' ' + '、'.join(codes)
    counts = Counter()
    related = []
    for scene in book.scenes:
        rows = book.reading(scene)
        changed = set()
        for code, old, new in message_changes(rows):
            changed.add(code)
            counts['增加' if new > old else '减少' if new < old else '相同'] += 1
        for run in review_runs(rows):
            if run.preceding:
                yield '前文提醒 ' + review_gap(run)
            if changed.intersection(run.codes) and len(run.codes) > 1:
                related.append('、'.join(run.codes))
    if related:
        yield '含改写的连续对白 ' + ' / '.join(related)
    if counts:
        yield '改写后的消息数按轮比较 ' + '，'.join(f'{name} {counts[name]} 轮' for name in ('增加', '减少', '相同'))


def summary(report=None):
    from app.ai_author import SAMPLE_FOCUS, SAMPLE_KINDS
    from app.ai_baseline import author_workspace
    from app.ai_review_patterns import FEATURES
    from tools.yachiyo_prompt_lab import replay
    if not author_workspace():
        raise ValueError('只有本机登记的作者工作区能查看跨版本复查报告。')
    try:
        reviews, skipped = Feedback().read()
    except sqlite3.Error as exc:
        raise ValueError('无法打开体验评价。') from exc
    print('固定体验版主动保存的评价', len(reviews), '未读', skipped)
    from tools.yachiyo_drafts import BOOKS, RewriteBook
    from app.ai_prompt_suite import read_suite
    cases, lessons = read_suite()
    for edition, source in BOOKS.items():
        try:
            book = RewriteBook(source)
            counts = book.counts()
            print('对白试写', edition, '保留', counts['kept'], '改写', counts['edited'], '删答', counts['removed'],
                  '换题', counts['unsuitable'], '待评', counts['pending'])
            for note in draft_notes(book):
                print(' ', note)
            for note in practice_notes(book, cases, lessons):
                print(' ', note)
        except (OSError, ValueError, sqlite3.Error):
            print('对白试写', edition, '暂时无法读取，其他组单独统计。')
    comparison_summary()
    result = review_report(report or replay(), reviews, skipped)
    for row in result['batches']:
        print(row['slot'], row['revision'], row['provider'] or '离线模拟')
        for (status, kind), count in sorted(row['counts'].items()):
            print('  ', status, SAMPLE_KINDS[kind], count)
        for (lesson, status), codes in sorted(row['revisit'].items()):
            print('  ', status, '有偏离，可复查 --lesson', lesson, '、'.join(codes))
        for focus, count in row['manual'].items():
            print('  自由试聊待人工归因', SAMPLE_FOCUS[focus], count)
        for lesson, hits in sorted(row['related'].items()):
            print('  相似线索', '、'.join(FEATURES[k] for k in hits), '可对照 --lesson', lesson)
    if result['batches']:
        print('只安排复查。相同输入限公开题的组装结果，不能证明服务、回复或观感相同。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest='command', required=True)
    create_cmd = command.add_parser('create')
    create_cmd.add_argument('slot')
    create_cmd.add_argument('--focus', required=True)
    create_cmd.add_argument('--topics', nargs='+', choices=TOPICS,
                            default=['X61', 'X64', 'X72', 'X76', 'X77', 'X63', 'X47', 'X29'])
    create_cmd.add_argument('--with-samples', action='store_true')
    create_cmd.add_argument('--stage-only', action='store_true', help='只准备本版，暂不切换最新版入口')
    select = command.add_parser('activate', help='切换到已经核对的固定版')
    select.add_argument('slot')
    select.add_argument('digest', help='准备时输出的清单摘要')
    command.add_parser('feedback')
    check_cmd = command.add_parser('check')
    check_cmd.add_argument('slot')
    args = parser.parse_args()
    if args.command == 'feedback':
        summary()
    elif args.command == 'activate':
        activate(args.slot, args.digest)
        print(HOME / '打开最新版.cmd')
    elif args.command == 'check':
        version_key(args.slot, '0' * 40)
        print(check(HOME / args.slot))
    else:
        create(args.slot, args.focus, {k: TOPICS[k] for k in args.topics}, args.with_samples,
               stage_only=args.stage_only)
