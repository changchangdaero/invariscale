"""`python -m invariscale ...` 로도 실행할 수 있게 하는 진입점.

설치된 `invariscale` 명령과 똑같이 cli.main() 을 부른다.
PATH 설정이 꼬여 `invariscale` 명령이 안 잡힐 때 대신 쓸 수 있다.
"""
import sys

from invariscale.cli import main

sys.exit(main())
