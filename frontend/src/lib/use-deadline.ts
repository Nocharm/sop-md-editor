// 기다림에 끝을 두는 약속 둘. 훅은 아니지만 타이머를 쓰므로 이 이름의 파일에 둔다(ESLint — 타이머는 src/lib/use-*.ts에만).

export function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** ended가 끝나거나 ms가 지나면 끝난다 */
export function endWithin(ended: Promise<void>, ms: number): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    void ended.then(() => {
      clearTimeout(timer);
      resolve();
    });
  });
}
