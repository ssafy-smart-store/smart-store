# 이 스테이션(.rdk)과 같은 폴더의 smart_store_scenario.py 를 읽어 실행한다.
# 시나리오를 고치려면 저 파일을 고치면 되고, 여기는 바꿀 필요 없음.
import os
import runpy
from robodk.robolink import Robolink

folder = Robolink().getParam('PATH_OPENSTATION')
runpy.run_path(os.path.join(folder, 'smart_store_scenario.py'), run_name='__main__')
